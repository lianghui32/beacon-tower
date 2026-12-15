"""
obs_doctor — 部署前自检（企业部署 / CI 预检用）

逐项检查安全配置、数据库连通性与迁移完整性、缓存可用性与演示账号凭据暴露面，
输出人类可读清单或 JSON（--json，便于流水线解析）；发现 fail 项时退出码 1，
加 --strict 时 warn 也视为不通过（用于生产发布门禁）。

    python manage.py obs_doctor
    python manage.py obs_doctor --json
    python manage.py obs_doctor --strict
"""
import json
import sys
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

_OK, _WARN, _FAIL = 'ok', 'warn', 'fail'
_PLACEHOLDERS = {'', 'change-me', 'changeme', 'secret', 'dev', 'test'}


class Command(BaseCommand):
    help = '部署前自检：安全配置 / 数据库 / 迁移 / 缓存 / 凭据暴露面'

    def add_arguments(self, parser):
        parser.add_argument('--json', action='store_true', help='以 JSON 输出检查结果')
        parser.add_argument('--strict', action='store_true', help='warn 项也返回非零退出码')

    def handle(self, *args, **options):
        checks = self._run_checks()
        failed = [c for c in checks if c['status'] == _FAIL]
        warned = [c for c in checks if c['status'] == _WARN]
        if options['json']:
            payload = {
                'ok': not failed and not (options['strict'] and warned),
                'summary': {
                    'ok': sum(1 for c in checks if c['status'] == _OK),
                    'warn': len(warned),
                    'fail': len(failed),
                },
                'checks': checks,
            }
            self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for c in checks:
                mark = {_OK: 'OK  ', _WARN: 'WARN', _FAIL: 'FAIL'}[c['status']]
                style = self.style.SUCCESS if c['status'] == _OK else (
                    self.style.WARNING if c['status'] == _WARN else self.style.ERROR)
                self.stdout.write(style(f'[{mark}] {c["name"]}: {c["detail"]}'))
            self.stdout.write('')
            self.stdout.write(
                f'结果：{sum(1 for c in checks if c["status"] == _OK)} 通过 / '
                f'{len(warned)} 警告 / {len(failed)} 失败'
            )
        if failed or (options['strict'] and warned):
            sys.exit(1)

    def _check(self, name, status, detail):
        return {'name': name, 'status': status, 'detail': detail}

    def _run_checks(self):
        checks = []
        # ---- 安全配置 ----
        if settings.DEBUG:
            checks.append(self._check(
                'debug', _WARN,
                'DEBUG 已开启：仅适合本地演示，对外部署请设 DJANGO_DEBUG=0'))
        else:
            checks.append(self._check('debug', _OK, 'DEBUG 已关闭'))

        secret = settings.SECRET_KEY or ''
        if len(secret) < 50 or secret.strip().lower() in _PLACEHOLDERS:
            checks.append(self._check(
                'secret_key', _FAIL, f'SECRET_KEY 过短或为占位值（当前 {len(secret)} 字符，建议 ≥50）'))
        else:
            checks.append(self._check('secret_key', _OK, f'SECRET_KEY 长度 {len(secret)}'))

        hosts = list(settings.ALLOWED_HOSTS or [])
        if '*' in hosts:
            checks.append(self._check(
                'allowed_hosts', _WARN,
                'ALLOWED_HOSTS 含通配符 *：演示方便但会接受任意 Host，生产请白名单'))
        elif not hosts:
            checks.append(self._check('allowed_hosts', _FAIL, 'ALLOWED_HOSTS 为空'))
        else:
            checks.append(self._check('allowed_hosts', _OK, f'已配置 {len(hosts)} 个 Host'))

        token = (settings.OBSERVABILITY.get('INGEST_TOKEN') or '').strip()
        if len(token) < 16 or token.lower() in _PLACEHOLDERS:
            checks.append(self._check(
                'ingest_token', _FAIL, '接入令牌过短或为占位值（建议 ≥32 字符随机串）'))
        else:
            checks.append(self._check('ingest_token', _OK, f'已配置（长度 {len(token)}）'))

        if settings.OBSERVABILITY.get('INGEST_TOKEN_PREVIOUS'):
            checks.append(self._check(
                'ingest_token_rotation', _WARN,
                '正在使用旧令牌轮换模式（OBS_INGEST_TOKEN_PREVIOUS 仍有效）：Agent 升级后请撤下'))
        else:
            checks.append(self._check('ingest_token_rotation', _OK, '未启用旧令牌宽限期'))

        # ---- 数据库与迁移 ----
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
            vendor = connection.vendor
            checks.append(self._check('database', _OK, f'连接正常（{vendor}）'))
            if vendor == 'sqlite' and not settings.DEBUG:
                checks.append(self._check(
                    'database_production', _WARN,
                    '生产环境仍在使用 SQLite：建议设置 OBS_DATABASE_URL 切到 PostgreSQL'))
            else:
                checks.append(self._check('database_production', _OK, f'数据库后端：{vendor}'))
        except Exception as exc:  # noqa: BLE001 — 诊断命令需要把异常变成检查结果
            checks.append(self._check('database', _FAIL, f'连接失败：{type(exc).__name__}'))
            checks.append(self._check('migrations', _FAIL, '数据库不可用，跳过迁移检查'))
            migrated_ok = False
        else:
            migrated_ok = True

        if migrated_ok:
            try:
                executor = MigrationExecutor(connection)
                plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
                if plan:
                    checks.append(self._check(
                        'migrations', _FAIL, f'存在 {len(plan)} 个未应用迁移（执行 migrate）'))
                else:
                    checks.append(self._check('migrations', _OK, '所有迁移已应用'))
            except Exception as exc:  # noqa: BLE001
                checks.append(self._check('migrations', _FAIL, f'迁移检查失败：{type(exc).__name__}'))

        # ---- 缓存 ----
        try:
            backend = settings.CACHES.get('default', {}).get('BACKEND', '')
            short = backend.rsplit('.', 1)[-1]
            cache.set('obs-doctor-probe', 'ok', 5)
            good = cache.get('obs-doctor-probe') == 'ok'
            cache.delete('obs-doctor-probe')
            if good:
                checks.append(self._check('cache', _OK, f'读写正常（{short}）'))
            else:
                checks.append(self._check('cache', _FAIL, f'读写结果不一致（{short}）'))
        except Exception as exc:  # noqa: BLE001
            checks.append(self._check('cache', _FAIL, f'缓存不可用：{type(exc).__name__}'))

        # ---- 凭据与静态资源暴露面 ----
        data_dir = Path(settings.DATA_DIR)
        cred_file = data_dir / 'demo_credentials.txt'
        if cred_file.exists() and settings.OBSERVABILITY.get('SHOW_DEMO_ACCOUNT'):
            checks.append(self._check(
                'demo_credentials', _WARN,
                '存在 demo_credentials.txt 且登录页展示演示账号：仅适用于对外演示环境'))
        else:
            checks.append(self._check('demo_credentials', _OK, '未公开演示账号凭据'))

        if not settings.DEBUG:
            static_root = Path(settings.STATIC_ROOT)
            if not static_root.exists() or not any(static_root.iterdir()):
                checks.append(self._check(
                    'staticfiles', _WARN,
                    f'{static_root} 为空：请先执行 collectstatic 并由反代伺服 /static/'))
            else:
                checks.append(self._check('staticfiles', _OK, f'已收集到 {static_root}'))
        else:
            checks.append(self._check('staticfiles', _OK, 'DEBUG 模式由 runserver 伺服'))

        return checks
