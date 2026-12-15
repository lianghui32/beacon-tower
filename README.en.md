# Beacon Tower · Self-Hosted Full-Stack Observability Platform

**GitHub**: <https://github.com/lianghui32/beacon-tower> · **Live Demo**: <https://beacon.lianghui.vip>
(read-only demo credentials are shown on the login page; Chinese documentation:
[README.md](README.md))

[![CI](https://github.com/lianghui32/beacon-tower/actions/workflows/ci.yml/badge.svg)](https://github.com/lianghui32/beacon-tower/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-44B78B?logo=django&logoColor=white)
![Tests](https://img.shields.io/badge/tests-141%20passing-2EA043)
![Coverage](https://img.shields.io/badge/coverage-%E2%89%A565%25-2EA043)
![Docker](https://img.shields.io/badge/deploy-Docker%20Compose-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **Beacon Tower** ("烽火台") is a self-contained observability and operations
> platform built with Django 5.2 — inspired by the ancient Chinese beacon-tower
> warning system: watch, collect, alert, respond, all in one closed loop.
>
> It covers **Metrics, Tracing, Logging**, frontend RUM, alerting, explainable
> analytics, SLO/error budgets, probing, inspection, self-healing actions and
> audit trails — **with zero mandatory external SaaS or CDN dependencies**.

## Why it stands out

- **One metric registry powers everything**: 18 built-in metrics + dynamic custom
  metrics feed dashboards, alert policies, anomaly detection, forecasting and
  correlation analysis from a single source (`monitor/registry.py`).
- **Full-stack in-house data collection**: request-timing middleware with SQL
  spans and W3C `traceparent` support, psutil host collector + lightweight remote
  agent, browser RUM SDK (vanilla JS, zero dependencies), Python logging handler,
  and token-protected HTTP ingest APIs.
- **Production-oriented reliability**:
  - request metrics are buffered in memory and written in batches (`bulk_create`),
    cutting p99 latency from 2190 ms to 251 ms under a 16-thread closed-loop
    benchmark (see [docs/BENCHMARK.md](docs/BENCHMARK.md));
  - background jobs (host collection, alert evaluation, probing, inspection)
    coordinate through database leases with compare-and-swap takeover — safe to
    scale workers horizontally without Redis/ZooKeeper;
  - web / worker / PostgreSQL deployment via Docker Compose, non-root image,
    graceful shutdown (`exec gunicorn`), readiness probe, and a deployment
    preflight command `python manage.py obs_doctor`.
- **Security is engineered and tested**: site-wide auth gate, least-privilege
  ingest tokens (write-only scopes + zero-downtime rotation), rate limiting,
  login brute-force protection, SSRF guard with redirect blocking, command
  allowlist for self-healing, Windows Junction pruning in cleaner, encrypted
  SMTP credentials, CSV injection protection, and three rounds of red-team
  review documented in [SECURITY.md](SECURITY.md).
- **Explainable analytics**: sliding-window 3σ anomaly detection, least-squares
  forecasting with R², Pearson correlation matrix, and log template clustering —
  all implemented with the Python standard library.
- **Built-in chaos lab**: one click generates slow requests, N+1 queries, 500s,
  log storms and CPU load so you can observe the full collect → analyze → alert
  loop in under 30 seconds.

## Architecture at a glance

```mermaid
flowchart LR
    RUM["rum.js"] -->|POST /rum/beacon/| GATE
    AGENT["obs_agent.py / external services"] -->|ingest APIs| GATE
    GATE["Auth gate + token scope"] --> MW["RequestTimingMiddleware<br/>TraceID / SQL spans"]
    MW --> BUF["Metric buffer<br/>batched bulk_create"] --> DB[("PostgreSQL / SQLite WAL")]
    GATE --> VIEWS["Dashboards / JSON APIs / /metrics"] --> DB
    WORKER["worker: lease-elected jobs<br/>host / alerts / probes / inspection"] --> DB
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Feature map

| Area | Highlights |
|---|---|
| **APM & Tracing** | Transaction analytics, P95/error-rate, TraceID waterfall, SQL spans, W3C Trace Context across services, slow-query sanitization |
| **Host monitoring** | Real psutil metrics, multi-host agent push, Top processes, 15s interval |
| **Frontend RUM** | PV/UV, TTFB/FCP/LCP percentiles, JS errors, API & resource monitoring, custom events |
| **Logs** | Logging handler auto-ingest, API ingest, keyword/level/source/trace_id filters, level histogram, CSV export |
| **Alerts & Ops** | for-duration debounce, recovery hysteresis, silence windows, incidents + MTTR, SLO error budgets, probing, inspections, assets, allowlisted self-healing, notification channels, audit log |
| **Analytics** | 3σ anomalies, linear forecast, Pearson correlation matrix, log template mining, reports, custom dashboards |
| **Platform** | Login gate, read-only demo account, ingest token rotation, Redis cache option, JSON logs, health/readiness probes, Prometheus `/metrics`, `obs_doctor` preflight |

See the full module table in the Chinese [README.md](README.md).

## Quick start

### One command (no Docker needed)

```bash
bash start.sh
```

Creates `.venv`, installs dependencies, migrates, seeds demo data on first run,
creates an admin (credentials written to `admin_credentials.txt`), and starts
**http://127.0.0.1:8014**.

### Manual

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py init_data
python manage.py createsuperuser
python manage.py runserver 8014
```

### Production (Docker Compose)

```bash
cp .env.example .env          # set DJANGO_SECRET_KEY / OBS_INGEST_TOKEN / OBS_PG_PASSWORD
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py obs_doctor
docker compose up -d --scale worker=3   # optional HA, lease election handles it
```

For reverse proxy, HTTPS, systemd, token rotation, backup and runbooks see
[docs/OPERATIONS.md](docs/OPERATIONS.md).

## API & docs

- [docs/API.md](docs/API.md) — auth, ingest endpoints, probe/Prometheus endpoints
- [docs/openapi.yaml](docs/openapi.yaml) — OpenAPI 3.0 contract
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — design decisions and data flow
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — deployment, scaling, runbooks
- [docs/BENCHMARK.md](docs/BENCHMARK.md) — benchmark methodology & results
- [SECURITY.md](SECURITY.md) — threat model, red-team log, hardening checklist
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to contribute

## Development & testing

```bash
pip install -r requirements-dev.txt
python -m ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test                     # 141 tests, in-memory SQLite, no external services
coverage run manage.py test && coverage report
```

CI runs lint, tests on Python 3.10 and 3.12, production deploy checks, coverage
gate (≥65%), CodeQL, and a Docker image build.

## Tech stack

Python 3.10+ · Django 5.2 · SQLite (WAL) / PostgreSQL 16 · gunicorn ·
psutil · cryptography (Fernet) · optional Redis · ECharts 5 (self-hosted) ·
vanilla JS RUM SDK · Python `ast` static diagnoser · standard-library algorithms.

## License

[MIT](LICENSE) © 2026 lianghui (lianghui32)
