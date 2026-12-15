# 架构设计（Architecture）

> 面向评审者与二次开发者：说明烽火台 Beacon Tower 的模块边界、请求与数据流、
> 关键工程决策及其权衡。部署操作见 [OPERATIONS.md](OPERATIONS.md)，安全设计见
> [SECURITY.md](../SECURITY.md)，接口契约见 [API.md](API.md) 与 [openapi.yaml](openapi.yaml)。

## 1. 设计目标与约束

| 目标 | 实现方式 |
|---|---|
| **自包含、可离线演示** | Django 单体 + SQLite(WAL) 开箱即用；图表库与地图 GeoJSON 全部本地自托管，零 CDN、零强制外部 SaaS |
| **生产可演进** | 一个环境变量切 PostgreSQL；web / worker / db 三角色分离；多副本靠数据库租约选主 |
| **可观测性三大支柱** | Metrics（主机 + 自定义指标）、Tracing（TraceID + SQL span + W3C `traceparent`）、Logging（Handler 自动入库 + 结构化 JSON 输出） |
| **可解释优先** | 3σ / 最小二乘 / 皮尔逊 / 模板聚类全部标准库手写，结论可回溯原始分钟序列 |
| **安全默认收紧** | 整站登录门禁、令牌最小作用域、SSRF 闸门、自愈白名单、清理 Junction 剪枝、审计留痕 |
| **可验证** | 141 个自动化用例 + CI（ruff / Django check / migration 完整性 / 覆盖率门禁 / Docker 构建） |

非目标（当前阶段的取舍）：不追求多租户 SaaS 的强隔离与计费，不做分布式追踪的
全量 span 存储（只保留请求 + SQL/视图切片），不引入 Kafka/ClickHouse 等重型组件。

## 2. 系统全景

```mermaid
flowchart LR
    subgraph Browser["浏览器"]
        RUM["rum.js 自研 SDK<br/>PV / 性能 / JS 异常 / API / 资源"]
    end

    subgraph Agents["外部 Agent / 服务"]
        AG["obs_agent.py<br/>psutil 采集"]
        EXT["业务服务 / 脚本<br/>日志 / 自定义指标"]
    end

    subgraph Web["web 角色（Django / gunicorn，可多副本）"]
        SEC["AuthRequiredMiddleware<br/>门禁 + 令牌作用域 + 演示只读"]
        TM["RequestTimingMiddleware<br/>TraceID / SQL span / 错误"]
        BUF["Metric Buffer<br/>内存队列 + 批量 bulk_create"]
        VIEWS["观测域视图 / JSON API"]
        PROM["/metrics Exposition"]
        LOGJ["loghub SQLiteLogHandler"]
    end

    subgraph Worker["worker 角色（可多副本，租约选主）"]
        LEASE["Leader Election<br/>monitor_tasklease CAS"]
        HC["主机采集 15s"]
        AE["告警评估 30s"]
        PR["拨测 5s"]
        IN["定时巡检 12h"]
    end

    subgraph Data["持久层"]
        DB[("PostgreSQL / SQLite WAL")]
    end

    RUM -->|POST /rum/beacon/| SEC
    AG -->|POST /api/ingest/host/| SEC
    EXT -->|POST /logs/api/ingest/| SEC
    EXT -->|POST /api/ingest/metrics/| SEC
    SEC --> TM --> BUF --> DB
    SEC --> VIEWS --> DB
    LOGJ --> DB
    PROM --> DB
    LEASE --> HC & AE & PR & IN
    HC & AE & PR & IN --> DB
```

**核心设计：一个指标注册表贯通全平台。** `monitor/registry.py` 提供统一的
`catalog()` 与 `series(key, minutes)`：总览、自定义大盘、告警策略、异常检测、
趋势预测、相关性分析全部从这里取数。新增指标只需注册一项，所有下游能力立即生效。

## 3. 一次请求的生命周期

1. **门禁**（`monitor/security.py`）：匿名访问页面 302 到登录页、API 返回 401；
   上报端点接受登录会话或令牌（当前 + 上一令牌双令牌平滑轮换）；令牌只放行写上报
   端点与 `/metrics`，读类 API 只认登录会话。
2. **追踪绑定**（`monitor/tracing.py`）：解析 W3C `traceparent`（非法输入拒绝且不
   影响请求），采纳上游 `trace_id` 或生成 128bit ID，写入 `contextvars`。
3. **采集**（`monitor/middleware.py`）：`force_debug_cursor` 捕获 SQL，组装
   request/SQL/view spans；慢查询做敏感字面量脱敏；客户端 IP 统一经
   `monitor/requestmeta.py` 解析（仅可信代理后信 XFF，取右起第 N 跳）。
4. **异步落库**（`monitor/buffer.py`）：请求线程只做一次 `put_nowait`（不碰 DB 写锁），
   后台 flusher 按"攒满 200 条或 1 秒"批量 `bulk_create`；失败重试 2 次（指数退避），
   队列满/重试用尽丢弃并计入 `/metrics` 指标，进程正常退出（atexit）排空。
5. **响应头**：回写 `X-Trace-Id` 与 `traceresponse`，请求内日志经 `TraceLogFilter`
   自动携带 `trace_id`，可在日志页与 APM 调用链按同一 ID 互查。

## 4. 后台任务与多副本协调

四个周期任务（主机采集 / 告警评估 / 拨测 / 定时巡检）各自持有一把数据库租约
（`monitor/leadership.py`）：

- `acquire` 由单条条件 UPDATE/INSERT 完成 compare-and-swap，SQLite 与 PostgreSQL
  共用同一套代码，不引入 Redis/ZooKeeper/K8s；
- `term` 每次易主 +1；续约节拍与任务节拍分离，长任务（如巡检）期间租约仍持续续约；
- 持有者宕机后，其余副本在 TTL（默认 60s，可调 `OBS_LEASE_TTL_SEC`）内自动接管；
- 只保证"同一时刻只有一个执行者"，不提供严格 fencing——因此四个任务都写成幂等
  （告警按策略去重合并，采集最多多一条点），正常退出时通过 atexit 主动交还租约；
- 进程内另有 `evaluate_lock` 防止"后台线程 + 页面立即评估"并发生成重复告警。

## 5. 数据与存储

| 域 | 主要模型 | 索引/保留策略 |
|---|---|---|
| APM | `RequestMetric`（含 spans JSON） | `(path, created_at)`、`duration_ms`、`geo_province, created_at`；默认保留 7 天 |
| 主机 | `HostMetric` | 按 `hostname` 查询；默认保留 7 天 |
| 前端 RUM | `RumEvent` | 按 type / created_at 聚合 |
| 日志 | `LogEntry` | 按 trace_id 关联 APM；保留 7 天 |
| 告警 | `AlertPolicy` / `AlertEvent` / `NotificationRecord` | 策略去重、for-duration、恢复迟滞、静默窗口 |
| 运维 | `ProbeTask` / `Incident` / `InspectionRun` / `SLO` / `Asset` / `HealAction` / `AuditLog` / `NotifyConfig` | 巡检保留 60 份、审计 90 天 |
| 平台 | `TaskLease` / `DashCard` / `CustomMetric` | — |

SQLite 连接初始化统一在 `config/__init__.py` 注册 PRAGMA：`journal_mode=WAL`、
`synchronous=NORMAL`、`busy_timeout=20000`、`foreign_keys=ON`。生产推荐
`OBS_DATABASE_URL=postgres://...`，`CONN_MAX_AGE=60` 常驻连接。

## 6. 告警与智能分析

- **告警状态机**：`for_minutes` 防抖（持续越限才触发，期间条件解除重置计时）→
  firing 事件 → `recovery_threshold` 迟滞（回到安全侧才恢复，防阈值附近 flapping）→
  resolved 事件 + 恢复通知；时间相近的告警自动聚合为 `Incident` 并统计 MTTR。
- **可解释算法**（`analytics/algorithms.py`）：滑动窗口 3σ 标注偏离倍数；
  最小二乘线性回归给出斜率与 R²；皮尔逊相关矩阵输出系数与方向解读；
  日志模板聚类把数字/ID/IP/路径归一化为占位符后聚合 Top 模板。

## 7. 可观测平台自身的可观测性

- `/api/health/`：存活探针（不查库）；
- `/api/ready/`：就绪探针（`SELECT 1` 检查数据库，200/503，不泄露内部错误）；
- `/metrics`：Prometheus 文本格式，覆盖 APM/主机/RUM/日志/告警/自定义指标，外加
  缓冲队列（`obs_metric_buffer_*`）与任务租约（`obs_task_is_leader` 等）自监控；
- 日志：默认带 `[trace=...]` 的文本格式；`OBS_LOG_FORMAT=json` 输出单行 JSON；
- `python manage.py obs_doctor`：部署前自检（DEBUG/密钥/Host/令牌/数据库/迁移/缓存/
  凭据暴露面），支持 `--json` 与 `--strict` 作为发布门禁。

## 8. 性能工程

- 写路径改造（逐条同步写 → 批量缓冲）：16 线程闭环压测 **QPS 74→91，
  p95 958→214ms，p99 2190→251ms，零错误**；用 `均值 = 并发/QPS` 拆清了 p50 抬升是
  排队假象；丢点上界与重试策略均有回归测试。详见 [BENCHMARK.md](BENCHMARK.md)。
- 热路径避免 N+1：总览/APM/日志/RUM 多处采用数据库聚合、`prefetch_related`、
  `values`/`annotate` 下推；`/metrics` 5 秒进程内缓存，避免全表聚合被高频抓取放大。
- 前端：ECharts 本地托管，公共 `common.js` 封装时间范围/轮询/转义，零构建步骤。

## 9. 安全架构

分层防线与威胁模型见 [SECURITY.md](../SECURITY.md)，核心原则：

1. 默认拒绝：整站门禁白名单最小化；令牌作用域最小化；演示账号默认只读；
2. 不可信输入：所有上报做大小限制、数值有限性校验、字段截断、级别/类型白名单；
3. 出站统一闸门：`ops/urlsafe.py` 校验协议/凭据/逐 IP 黑名单/禁重定向；
4. 高危动作：自愈命令白名单（拒绝 `.bat/.cmd`、`shell=False`）、清理路径剪枝
   符号链接/Junction、进程级互斥、全量审计；
5. 机密保护：SMTP 授权码 Fernet 密文、SQL 慢查询脱敏、CSV 注入防护、
   生产环境安全响应头与 Cookie 开关。

## 10. 演进路线

- 缓存/限速跨进程：已支持 `OBS_CACHE_URL=redis://...` 接入 Redis；
- 进一步拆分：采集写入与查询可拆为不同数据库角色/只读副本；
- APM：保留现有轻量 span 模型，可扩展 OpenTelemetry OTLP 接收适配器；
- 告警：通知渠道已支持 SMTP/企业微信/钉钉/Webhook，可增加值班表与升级策略；
- 前端：模板与公共 JS 可逐步模块化，项目本身保持"零构建步骤"的开箱体验。
