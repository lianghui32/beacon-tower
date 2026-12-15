# API 参考（API Reference）

> 机器可读的 OpenAPI 3.0 契约见 [openapi.yaml](openapi.yaml)（覆盖上报与探针端点）。
> 平台内大多数页面数据接口为同源 AJAX JSON，要求登录会话（含 CSRF），不在 OpenAPI
> 中展开；本文档给出完整接口面与调用示例。

## 1. 认证与通用约束

| 项 | 规则 |
|---|---|
| 浏览器接口 | 登录会话（Cookie），整站登录门禁 `AuthRequiredMiddleware` |
| 上报接口鉴权 | `X-OBS-Token: <token>`、`Authorization: Bearer <token>` 或登录会话；`?token=` 仅为旧 Agent 兼容保留 |
| 令牌作用域 | 仅 `/api/ingest/*`（不含读接口）、`/logs/api/ingest/`、`/rum/beacon/`、精确 `/metrics` |
| 令牌轮换 | `OBS_INGEST_TOKEN` 为当前令牌；`OBS_INGEST_TOKEN_PREVIOUS` 在轮换宽限期继续有效，可随时撤下 |
| 限速 | 上报端点默认 120 次/分钟/IP，超限返回 `429`；`OBS_RATE_LIMIT_SCALE` 可整体放宽（压测用） |
| 请求体上限 | Django 默认 2.5MB，超限返回 `413`；单批条数上限：指标 200、主机 1、日志 500、RUM 200 |
| 数值约束 | 非有限数（NaN/Infinity）丢弃；百分比钳制 0–100；整数防 SQLite 溢出 |
| 通用错误 | `{"ok": false, "error": "<message>"}`，状态码 400/401/413/429 |

未认证时：`/api/*`、`/rum/beacon/`、`/logs/api/` 等 API 前缀返回 `401 JSON`；
页面路径返回 `302` 跳转登录页。

## 2. 上报接口

### 2.1 自定义指标 `POST /api/ingest/metrics/`

请求体为单个对象或数组（上限 200 条）：

```json
{"name": "order_queue_length", "value": 37, "labels": {"queue": "refund"}}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | string | 必填，截断至 64 字符 |
| `value` | number | 有限数值；NaN/Infinity/非数字条目被丢弃 |
| `labels` | object | 可选，序列化后截断至 1000 字符 |

响应：`200 {"ok": true, "accepted": 1}`；非法 JSON `400`；超大 `413`。

```bash
curl -X POST http://127.0.0.1:8014/api/ingest/metrics/ \
  -H "X-OBS-Token: $OBS_INGEST_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"order_queue_length","value":37,"labels":{"queue":"refund"}}'
```

### 2.2 远程主机指标 `POST /api/ingest/host/`

请求体为单个 JSON 对象，`hostname` 必填：

```json
{
  "hostname": "web-1",
  "cpu_percent": 23.5, "cpu_cores": 4, "load_avg": 0.42,
  "mem_percent": 61.2, "mem_used_mb": 4900, "mem_total_mb": 8192,
  "disk_percent": 55.0, "disk_used_gb": 120.5, "disk_total_gb": 220.0,
  "net_sent_kbps": 42.1, "net_recv_kbps": 180.3,
  "proc_count": 210, "tcp_conns": 48
}
```

百分比钳制到 0–100、非负钳制、字段截断；成功返回
`200 {"ok": true, "id": 123, "hostname": "web-1"}`，并自动登记资产台账。

### 2.3 日志接入 `POST /logs/api/ingest/`

请求体为单条或数组（上限 500 条）：

```json
[{"level": "ERROR", "source": "payment", "logger": "pay",
  "message": "订单 20260926 创建失败", "extra": {"order_id": 42}}]
```

- `level` 白名单：`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`（其他归一为 `INFO`）；
- `message` 必填，截断 4000 字符；
- 链路关联：请求头 `traceparent: 00-<32hex>-<16hex>-<01>` 会覆盖每条日志；
  也可在单条中传 `trace_id`（1–32 位小写 hex）。

响应：`200 {"ok": true, "accepted": 1}`。

### 2.4 前端 RUM `POST /rum/beacon/`

由 `static/rum.js` 批量上报，事件类型：

| `type` | 主要字段 |
|---|---|
| `pv` | `page_url`、`referrer`、`session_id`、`device`、`screen`、`app` |
| `perf` | `ttfb_ms`、`dom_ready_ms`、`load_ms`、`fp_ms`、`fcp_ms`、`lcp_ms` |
| `api` | `api_url`、`api_method`、`api_status`、`api_duration_ms`、`api_ok` |
| `error` | `err_message`、`err_stack` |
| `resource` | `r_type`、`r_url`、`r_duration_ms`、`r_size_kb` |
| `custom` | `event_name`、`payload` |

响应：`200 {"ok": true, "accepted": N}`。

## 3. 探针与 Prometheus

### `GET /api/health/`（公开，存活探针）

不访问数据库，用于判断进程存活。

```json
{"ok": true, "service": "beacon-tower", "time": "2026-12-16 10:00:00"}
```

### `GET /api/ready/`（公开，就绪探针）

检查数据库 `SELECT 1`；不可用时返回 `503` 且不泄露异常细节：

```json
{"ok": true, "service": "beacon-tower", "checks": {"database": "ok"}, "time": "..."}
```

### `GET /metrics`（令牌或登录会话）

Prometheus 文本格式（`text/plain; version=0.0.4`），包含：

- `django_requests_*`、`django_request_errors_*`、`django_sql_queries_*`、`django_slow_queries_*`
- `host_*`（按 `host` 标签，近 5 分钟活跃主机）
- `rum_pageviews_total`、`rum_js_errors_total`、`rum_api_*`
- `log_entries_total`、`log_errors_total`
- `alert_events_firing`
- `custom_metric_*`
- 平台自监控：`obs_metric_buffer_written_total` / `_dropped_total` / `_errors_total` /
  `_pending`，`obs_task_is_leader` / `obs_task_lease_term` / `obs_task_lease_ttl_seconds`

## 4. 页面与只读数据接口（需登录会话）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/monitor/api/overview/?minutes=60` | 总览 KPI/趋势/健康表 |
| GET | `/monitor/apm/api/transactions/?minutes=60` | APM 接口分析 |
| GET | `/monitor/apm/api/traces/?minutes=60&slow=1&error=1` | 调用链列表 |
| GET | `/monitor/apm/api/transactions/export/` | APM CSV 导出（防公式注入） |
| GET | `/monitor/api/metric/?key=host.cpu_percent&minutes=60` | 注册表任意指标序列 |
| GET | `/logs/api/search/?q=&level=&source=&trace_id=&minutes=1440&page=1` | 日志检索 + 直方图 |
| GET | `/logs/api/export/?...` | 日志 CSV 导出（上限 20000 行） |
| GET | `/rum/api/overview/` `/perf/` `/errors/` `/api-calls/` `/resources/` `/custom/` | RUM 各分析域 |
| GET | `/hosts/api/host/?hostname=&minutes=60` | 主机趋势与摘要 |
| GET | `/cleaner/api/estimate/<item>/` | 清理空间预估（staff） |
| POST | `/cleaner/api/clean/<item>/` | 执行清理（staff，CSRF） |

> 完整页面路由见 `README.md` 功能全景表与 `config/urls.py`。
> 演示只读账号对一切非 GET 请求返回 403，并拦截敏感前缀页面。
