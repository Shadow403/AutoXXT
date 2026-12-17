"""统一日志配置。"""
from __future__ import annotations

import logging
import sys
from typing import Any

from loguru import logger

logger.remove()
logger.add(
    sys.stderr,
    level="INFO",
    format=(
        "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>"
    ),
)


class InterceptHandler(logging.Handler):
    """把标准 logging（uvicorn 启动/访问/错误日志、第三方库）统一转发到 loguru。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # 找到真正调用 logging 的业务帧，保留 loguru 的 name:function 风格
        frame: Any = logging.currentframe()
        depth = 2
        while frame is not None and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        message = record.getMessage()
        log_record = logger.patch(
            lambda r: r.update(name=record.name, function=record.funcName)
        )
        if record.exc_info:
            log_record.opt(depth=depth, exception=record.exc_info).log(
                level, "{}", message
            )
        else:
            log_record.opt(depth=depth).log(level, "{}", message)


def setup_standard_logging(level: int = logging.INFO) -> None:
    """所有标准 logging 输出也使用与 loguru 完全相同的格式。

    这样 uvicorn 的 ``INFO:     127.0.0.1:... - "GET ..."`` 和
    ``2026-... | INFO | app.xxx:func - ...`` 不再混排，而是统一为：
    ``YYYY-MM-DD HH:mm:ss.SSS | LEVEL    | logger:function - message``
    """
    handler = InterceptHandler()
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in (
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "uvicorn.config",
        "uvicorn.server",
        "uvicorn.protocols",
        "fastapi",
    ):
        target = logging.getLogger(name)
        target.handlers = [handler]
        target.propagate = False
        target.setLevel(level)


setup_standard_logging()

__all__ = ["logger", "InterceptHandler", "setup_standard_logging"]
