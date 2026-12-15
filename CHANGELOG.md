# 更新日志（Changelog）

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，
版本号遵循语义化版本。早期提交历史见 Git 记录（`git log --oneline`）。

## [Unreleased]

### Added

- **统一客户端 IP 解析**（`monitor/requestmeta.py`）：APM 采集、审计、接口限速、
  登录防爆破共用同一口径；默认只信 `REMOTE_ADDR`，可信代理后按
  `OBS_TRUSTED_PROXY_HOPS`（默认 1）取 X-Forwarded-For 从右往左第 N 跳，
  修复反代部署下"限速按代理 IP 全局共享 / 审计与采集 IP 不一致"的问题。
- **接入令牌零停机轮换**：新增 `OBS_INGEST_TOKEN_PREVIOUS`，当前令牌与上一个令牌
  在宽限期内同时有效。
- **就绪探针 `/api/ready/`**：检查数据库连通性（200/503，不泄露异常细节），与
  不查库的存活探针 `/api/health/` 分离；Compose 健康检查与 `start.sh --docker`
  改为等待就绪探针。
- **结构化 JSON 日志**：`OBS_LOG_FORMAT=json`（`monitor/logging_ext.py`），
  自动携带 `trace_id` 与异常堆栈，便于 ELK/Loki 采集；`OBS_LOG_LEVEL` 可调级别。
- **Redis 分布式缓存可选接入**：`OBS_CACHE_URL=redis://...` 让多进程/多副本部署的
  限速与登录锁定计数跨进程共享；默认仍为零配置进程内缓存。
- **部署自检命令** `python manage.py obs_doctor`（`--json` / `--strict`）：检查
  DEBUG、密钥/令牌强度、ALLOWED_HOSTS、数据库与迁移、缓存、演示凭据暴露面、
  静态文件收集；可作为发布流水线门禁。
- **可信代理 HTTPS 协议识别**：`OBS_TRUST_PROXY_SSL=1` 启用
  `SECURE_PROXY_SSL_HEADER`。
- **开源工程化**：`docs/ARCHITECTURE.md`、`docs/API.md`、`docs/OPERATIONS.md`、
  `docs/openapi.yaml`、`README.en.md`、CONTRIBUTING / CODE_OF_CONDUCT / Issue 模板 /
  PR 模板 / Dependabot / CodeQL / pre-commit / Makefile / .coveragerc。
- **CI 升级**：Python 3.10 + 3.12 矩阵、部署安全检查（`check --deploy`）、
  覆盖率门禁（≥65%）、Docker 镜像构建验证、并发取消与最小权限声明。

### Changed

- Docker 生产镜像 CMD 末尾使用 `exec gunicorn`，容器 `SIGTERM` 直达 gunicorn，
  优雅停机时请求指标缓冲区正常排空。
- 安全响应头（`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`）
  在开发与生产环境统一开启。
- SQLite PRAGMA 初始化统一收敛到 `config/__init__.py`，移除 `monitor/apps.py`
  的重复注册。
- 依赖版本增加上界约束，生产镜像增加 `redis` 依赖。

### Fixed

- 上报接口（自定义指标 / 主机 Agent）在请求体超过 `DATA_UPLOAD_MAX_MEMORY_SIZE`
  时稳定返回 413，而不是 500。
- 反向代理场景下审计、限速、登录锁定、APM 采集客户端 IP 取值不一致。

### Tests

- 新增 16 个用例（共 141 个）：客户端 IP 口径/跳数/限速/审计一致性、令牌轮换（含非 ASCII 令牌稳定 401）、
  健康与就绪探针（含数据库故障 503）、JSON 日志格式化、`obs_doctor`、
  超大请求体 413。

## 早期里程碑（摘要）

- 可观测平台主体：APM（TraceID + SQL span 瀑布图 + W3C Trace Context）、
  主机 psutil 采集与多机 Agent、日志服务、前端 RUM SDK、告警引擎
  （for-duration / 恢复迟滞 / 静默）、智能分析（3σ / 线性回归 / 皮尔逊 / 日志模板）、
  报表、自定义大盘、故障演练。
- 运维中心：拨测、故障单与 MTTR、巡检健康评分与容量预测、SLO 错误预算、
  资产台账、白名单自愈、通知渠道、操作审计、清理加速中心。
- 可靠性与安全工程：请求指标批量缓冲（p99 2190→251ms）、后台任务租约选主
  （多副本自动接管）、三轮红队审查与回归测试、SSRF 闸门、Junction 逃逸防护、
  SMTP 授权码加密、Docker Compose 三角色生产编排。
- 性能基准报告 `docs/BENCHMARK.md` 与三轮线上截图。
