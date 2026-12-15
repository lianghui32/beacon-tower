# 运维手册（Operations Runbook）

> 面向部署与值班人员：拓扑选择、环境变量、反向代理、HTTPS、扩缩容、令牌轮换、
> 备份恢复、升级步骤与常见故障排查。架构原理见 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 1. 部署形态

| 形态 | 适用场景 | 组成 |
|---|---|---|
| 本地一键 | 演示 / 开发 / 面试展示 | `bash start.sh`：venv + SQLite + runserver（自动拉起后台线程） |
| Docker Compose | 生产推荐 | `db`(PostgreSQL 16) + `web`(gunicorn，可多副本) + `worker`(可多副本，租约选主) |
| systemd 直跑 | 已有宿主 PG + nginx、无 Docker | `beacon.service`(gunicorn) + `beacon-worker.service`(`obs_workers`) |

### Docker Compose

```bash
cp .env.example .env          # 至少填写 DJANGO_SECRET_KEY / OBS_INGEST_TOKEN / OBS_PG_PASSWORD
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py obs_doctor
```

- web 默认只绑 `127.0.0.1:8014`，由宿主机反代对外；`OBS_PUBLISH_ADDR=0.0.0.0` 才能直连；
- `docker compose up -d --scale worker=3` 安全：四个周期任务由数据库租约选主；
- 镜像内不含任何密钥，`/data` 命名卷保存密钥/令牌/演示凭据/SQLite 兜底库；
- `staticfiles` bind 挂载到 `./staticfiles`，由 nginx 伺服 `/static/`。

### systemd 直跑示例

```ini
# /etc/beacon.env
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=obs.example.com
DJANGO_ALLOW_ALL_HOSTS=0
DJANGO_SECRET_KEY=<64+ 字符随机串>
OBS_INGEST_TOKEN=<32+ 字符随机串>
OBS_DATABASE_URL=postgres://obs:***@127.0.0.1:5432/obs
OBS_DATA_DIR=/var/lib/beacon
OBS_STATIC_ROOT=/var/lib/beacon/static
OBS_TRUST_XFORWARDED_FOR=1
OBS_TRUSTED_PROXY_HOPS=1
DJANGO_SECURE_COOKIES=1
DJANGO_CSRF_TRUSTED_ORIGINS=https://obs.example.com
OBS_CACHE_URL=redis://127.0.0.1:6379/0
OBS_LOG_FORMAT=json
```

```ini
# /etc/systemd/system/beacon.service
[Service]
User=beacon
WorkingDirectory=/opt/beacon-tower
EnvironmentFile=/etc/beacon.env
ExecStart=/opt/beacon-tower/.venv/bin/gunicorn config.wsgi:application \
  --workers 2 --threads 4 --bind 127.0.0.1:8014 --timeout 60 --graceful-timeout 30 --access-logfile -
Restart=on-failure

# /etc/systemd/system/beacon-worker.service
[Service]
User=beacon
WorkingDirectory=/opt/beacon-tower
EnvironmentFile=/etc/beacon.env
ExecStart=/opt/beacon-tower/.venv/bin/python manage.py obs_workers
Restart=on-failure
```

> 多进程/多副本 web 时，**务必设置 `OBS_CACHE_URL=redis://...`**，否则接口限速与
> 登录防爆破计数是进程内缓存，每个 worker 各自计数，实际额度会被放大 N 倍。

## 2. 环境变量速查

完整清单见 `README.md` 第四节与 `.env.example`。按主题分组：

| 主题 | 变量 | 说明 |
|---|---|---|
| 基础 | `DJANGO_DEBUG` / `DJANGO_SECRET_KEY` / `DJANGO_ALLOWED_HOSTS` / `DJANGO_ALLOW_ALL_HOSTS` | 生产必须 `DEBUG=0`、`ALLOW_ALL_HOSTS=0` |
| 数据库 | `OBS_DATABASE_URL` / `OBS_DATA_DIR` / `OBS_STATIC_ROOT` | PG URL；可写数据与静态目录 |
| 令牌 | `OBS_INGEST_TOKEN` / `OBS_INGEST_TOKEN_PREVIOUS` | 当前令牌 / 轮换宽限期旧令牌 |
| 可信反代 | `OBS_TRUST_XFORWARDED_FOR` / `OBS_TRUSTED_PROXY_HOPS` / `OBS_TRUST_PROXY_SSL` | 统一客户端 IP 解析（审计/限速/登录锁定/APM）与 HTTPS 协议识别 |
| HTTPS | `DJANGO_SECURE_COOKIES=1` + `DJANGO_CSRF_TRUSTED_ORIGINS` | Secure Cookie、HSTS、CSRF 白名单 |
| 缓存 | `OBS_CACHE_URL` | Redis URL；多进程共享限速/锁定计数 |
| 采集缓冲 | `OBS_METRIC_BUFFER*` | 批量阈值/刷新周期/队列上限/同步退化开关 |
| 后台任务 | `OBS_DISABLE_WORKERS` / `OBS_WORKERS_ENABLED` / `OBS_LEASE_TTL_SEC` / `OBS_INSPECT_INTERVAL_HOURS` | worker 角色与租约 |
| 日志 | `OBS_LOG_FORMAT` / `OBS_LOG_LEVEL` | `text` 或 `json` |
| 安全边界 | `OBS_HEAL_CMD_ALLOWLIST` / `OBS_ALLOW_LOOPBACK_URL` / `OBS_ALLOW_PRIVATE_URL` / `OBS_SHOW_DEMO_ACCOUNT` | 自愈白名单、出站 URL 开关、演示账号展示 |

## 3. 反向代理（nginx）参考

```nginx
server {
    listen 443 ssl http2;
    server_name obs.example.com;
    # ssl_certificate / ssl_certificate_key ...

    # 若在 Cloudflare 橙云后：先恢复真实客户端 IP（缺这步所有人会记成 CF 出口 IP）
    # set_real_ip_from <CF 段>;
    # real_ip_header CF-Connecting-IP;

    location /static/ {
        alias /opt/beacon-tower/staticfiles/;
        expires 7d;
        add_header Cache-Control "public, immutable";
    }

    location / {
        proxy_pass http://127.0.0.1:8014;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;  # 或 $remote_addr
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 65s;
    }

    # 可选：登录页额外限速（应用层已有用户名/IP 维度防爆破）
    location = /accounts/login/ {
        limit_req zone=login burst=5 nodelay;
        proxy_pass http://127.0.0.1:8014;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**XFF 取值规则**：应用默认 `OBS_TRUSTED_PROXY_HOPS=1`，取 `X-Forwarded-For`
**从右往左第 1 跳**（最近可信代理写入的值），避免客户端预填的左侧伪造值生效。
若链路是"客户端 → CDN → nginx → 应用"且两层代理都追加 XFF，则设
`OBS_TRUSTED_PROXY_HOPS=2`。不建议直接信任 `X-Forwarded-For $proxy_add_x_forwarded_for`
且跳数配置过大。

## 4. 健康检查与优雅停机

| 端点 | 用途 | 行为 |
|---|---|---|
| `GET /api/health/` | 存活探针（liveness） | 不查库，进程能响应即 200 |
| `GET /api/ready/` | 就绪探针（readiness） | `SELECT 1` 成功 200，数据库故障 503 |
| `GET /metrics` | Prometheus 抓取 | 需令牌或登录会话；5 秒缓存 |

- Compose 的 web 健康检查使用 `/api/ready/`；`start.sh --docker` 也等待该端点；
- Dockerfile 末尾用 `exec gunicorn`，容器收到 `SIGTERM` 时 gunicorn 优雅退出，
  worker 退出触发缓冲区 atexit 排空（避免丢最后一个批次）；
- worker 进程退出时 atexit 主动交还四把任务租约，其他副本无需等满 TTL。

## 5. 部署前自检与发布门禁

```bash
# 人类可读清单
python manage.py obs_doctor

# CI / 发布流水线：JSON 输出 + 警告也视为失败（严格模式）
python manage.py obs_doctor --json --strict

# Django 部署安全检查 + 系统检查 + 迁移完整性
DJANGO_DEBUG=0 python manage.py check --deploy --fail-level ERROR
python manage.py check
python manage.py makemigrations --check --dry-run
```

`obs_doctor` 检查项：`DEBUG`、`SECRET_KEY` 强度、`ALLOWED_HOSTS` 通配符、接入令牌
强度、令牌轮换宽限期、数据库连通性、SQLite 生产告警、未应用迁移、缓存读写、
演示账号凭据暴露面、静态文件是否已收集。

## 6. 接入令牌轮换（零停机）

1. 生成新令牌作为 `OBS_INGEST_TOKEN`，把旧令牌放到 `OBS_INGEST_TOKEN_PREVIOUS`；
2. 滚动重启 web / worker（无需中断 Agent）；
3. 分批更新各服务器上的 `obs_agent.py`（`OBS_INGEST_TOKEN` 环境变量）与外部日志/
   指标上报方，观察 `/api/ingest/*` 无 401；
4. 清空并移除 `OBS_INGEST_TOKEN_PREVIOUS`，再次滚动重启。
   `obs_doctor` 会在启用旧令牌时给出 WARN 提醒。

## 7. 扩缩容与性能调优

- **web 副本**：无状态，可水平扩展；前提是 PostgreSQL + `OBS_CACHE_URL`（Redis）；
  静态文件由反代共用（或每副本 collectstatic）；
- **worker 副本**：无状态，可任意扩容，内部租约选主；扩容不加吞吐（只提高 HA），
  单个 worker 的四个线程处理四类周期任务，数据量大时可进一步按任务拆分部署；
- **collector**：HOST_INTERVAL / RETENTION_DAYS / ALERT_* 在 `config/settings.py`
  的 `OBSERVABILITY` 中集中配置；
- **提取瓶颈**：`/metrics` 已做 5s 缓存；日志/APM 大表依赖 `created_at` 索引与
  后台定期清理；
- **缓冲区**：若 `obs_metric_buffer_dropped_total` 持续增长，先查数据库写延迟
  （SQLite → PostgreSQL），再评估调大 `OBS_METRIC_BUFFER_QUEUE_SIZE` 或 flush 频率。

## 8. 备份与恢复

### PostgreSQL（Compose）

```bash
# 备份
docker compose exec -T db pg_dump -U obs -Fc obs > backup_$(date +%Y%m%d_%H%M).dump
# 恢复（先停 web/worker 或确认可丢失增量）
docker compose exec -T db pg_restore -U obs -d obs --clean --if-exists < backup_xxx.dump
```

定期备份 `/data` 卷（含 `.secret_key`、加密的 SMTP 授权码依赖的同一密钥——
**密钥丢失将无法解密已保存的通知渠道密码**）。

### SQLite（本地/小规模）

```bash
python - <<'PY'
import sqlite3
src = sqlite3.connect('db.sqlite3')
dst = sqlite3.connect('db.sqlite3.bak')
src.backup(dst)
PY
```

## 9. 升级步骤

1. 阅读 `CHANGELOG.md` 的破坏性变更说明；
2. 备份数据库与 `/data` 卷；
3. 拉取新代码 / 构建新镜像（依赖范围已锁定在 requirements*.txt）；
4. 先对 web 执行 `python manage.py migrate --noinput`（Compose 启动自动执行）；
5. 滚动重启 web → worker；检查 `/api/ready/`、`obs_doctor`、`/metrics` 与告警无异常；
6. 回滚预案：`docker compose up -d --scale worker=1 --no-deps` 回旧镜像并恢复库备份。

## 10. 常见故障排查

| 现象 | 排查顺序 |
|---|---|
| `/api/ready/` 返回 503 | 数据库进程/连接串/密码；`docker compose logs db`；`obs_doctor` 的 database/migrations 项 |
| 页面 400 CSRF / 登录后立刻掉线 | `DJANGO_CSRF_TRUSTED_ORIGINS` 是否含完整 scheme+域名；HTTPS 反代是否设 `OBS_TRUST_PROXY_SSL=1` 与 `DJANGO_SECURE_COOKIES=1` |
| 匿名/所有访客共享限速、审计 IP 都是同一个 | 反代后是否设 `OBS_TRUST_XFORWARDED_FOR=1`；XFF 跳数 `OBS_TRUSTED_PROXY_HOPS` 是否符合实际层数 |
| `/metrics` 显示 `obs_metric_buffer_dropped_total` 增长 | 数据库写锁/连接故障；查日志 `RequestMetric 批量落库失败`；调大队列或切 PostgreSQL |
| 多副本 worker 行为异常/重复采集 | 查 `TaskLease` 表与 `/metrics` 的 `obs_task_lease_*`；确认各节点时钟同步（NTP）；`OBS_LEASE_TTL_SEC` 是否过短 |
| 登录被 429 | 检查用户名/IP 失败计数（缓存）；Redis 可用性（`OBS_CACHE_URL`）；等待窗口过期或清缓存键 `obs-login-fail:*` |
| 页面无样式 | `DEBUG=0` 下是否执行 `collectstatic`，nginx `alias` 是否指向 `OBS_STATIC_ROOT` |
| 通知/拨测失败 | 通知渠道配置与测试发送；出站 URL 是否被 `OBS_ALLOW_PRIVATE_URL` / SSRF 闸门拦截；查看操作审计与日志 |
| 告警不触发 | 策略是否静默、`for_minutes` 观察期是否满足、恢复阈值/迟滞、评估窗口内均值；手动点"立即评估"并看后台线程租约 |
