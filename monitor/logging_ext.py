"""
monitor/logging_ext.py — 结构化日志格式化器

OBS_LOG_FORMAT=json 时启用：每条日志输出一行 JSON（timestamp/level/logger/message，
请求上下文自动带 trace_id，异常带完整堆栈），便于 ELK / Loki / CloudWatch 等
日志系统采集与按 trace_id 检索。默认仍是人类可读文本格式。
"""
import json
import logging
from datetime import datetime, timezone as dt_timezone


class JsonFormatter(logging.Formatter):
    """单行 JSON 日志格式化器（与 TraceLogFilter 配合使用）"""

    def format(self, record):
        created = datetime.fromtimestamp(record.created, tz=dt_timezone.utc)
        payload = {
            'timestamp': created.isoformat(timespec='milliseconds').replace('+00:00', 'Z'),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
        }
        trace_id = getattr(record, 'obs_trace_id', '')
        if trace_id:
            payload['trace_id'] = trace_id
        if record.exc_info:
            payload['exception'] = self.formatException(record.exc_info)
        if record.stack_info:
            payload['stack'] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False)
