from django.apps import AppConfig


class MonitorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitor'
    verbose_name = '全栈可观测运维平台'

    def ready(self):
        # SQLite PRAGMA（WAL / synchronous / busy_timeout / foreign_keys）统一在
        # config/__init__.py 的 connection_created 信号里注册，避免两处重复设置。
        from .workers import maybe_start_workers
        maybe_start_workers()
