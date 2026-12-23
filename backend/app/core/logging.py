"""统一日志配置：所有模块通过 get_logger(__name__) 获取 logger。

每行都带请求编号，与响应头 X-Request-ID 一致，用户报错时可以直接定位。
"""

import json
import logging
import sys
from datetime import UTC, datetime

from app.core.config import settings
from app.core.scope import request_id

_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(request_id)s | %(name)s | %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


class _RequestId(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get() or "-"
        return True


class JsonFormatter(logging.Formatter):
    """每行一个 JSON 对象，供日志平台采集。"""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def configure_logging() -> None:
    """在应用启动时调用一次；幂等。"""
    global _configured
    if _configured:
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_RequestId())
    handler.setFormatter(
        JsonFormatter()
        if settings.log_format == "json"
        else logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)
    )

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())

    for noisy in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(noisy).handlers.clear()
        logging.getLogger(noisy).propagate = True
    # 访问日志由 RequestContextMiddleware 输出，带请求编号和耗时
    logging.getLogger("uvicorn.access").disabled = True

    _configured = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
