"""统一配置应用与 Uvicorn 的控制台、按日轮转文件和敏感信息脱敏，兼容 Windows 多进程写日志。"""

from __future__ import annotations

import logging
import logging.config
import logging.handlers
import os
from pathlib import Path
from typing import Optional

from backend.common.redaction import RedactingFormatter

_initialized = False

STANDARD_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
STANDARD_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class SafeRotatingFileHandler(logging.handlers.TimedRotatingFileHandler):
    """
    Windows 多进程安全的轮转日志处理器。
    当日志文件被其他进程占用导致重命名失败时，不抛异常、不中断请求。
    """

    def doRollover(self):
        """多进程同时轮转导致文件暂时不可操作时，重新打开日志文件继续写入。"""
        if not os.path.exists(self.baseFilename):
            # 文件已被其他进程重命名，直接重建
            self.stream = self._open()
            return
        try:
            super().doRollover()
        except PermissionError:
            # Windows 多进程文件锁冲突 → 跳过本次轮转，不中断业务
            self.stream = self._open()


def _resolve_defaults(
    log_dir: Optional[str] = None,
    log_level: Optional[str] = None,
    log_max_days: Optional[int] = None,
) -> tuple[str, str, int]:
    from backend.config.config import LOG_DIR, LOG_LEVEL, LOG_MAX_DAYS  # noqa: E402

    return (
        log_dir or LOG_DIR,
        log_level or LOG_LEVEL,
        log_max_days if log_max_days is not None else LOG_MAX_DAYS,
    )


def _build_log_config(log_dir: str, log_level: str, log_max_days: int) -> dict:
    """构建 dictConfig 兼容的配置字典。"""
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "()": "backend.common.redaction.RedactingFormatter",
                "format": STANDARD_FORMAT,
                "datefmt": STANDARD_DATE_FORMAT,
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": log_level,
                "formatter": "standard",
                "stream": "ext://sys.stderr",
            },
            "app_file": {
                "class": "backend.common.logging_config.SafeRotatingFileHandler",
                "level": log_level,
                "formatter": "standard",
                "filename": str(log_path / "app.log"),
                "when": "midnight",
                "interval": 1,
                "backupCount": log_max_days,
                "encoding": "utf-8",
            },
            "error_file": {
                "class": "backend.common.logging_config.SafeRotatingFileHandler",
                "level": "ERROR",
                "formatter": "standard",
                "filename": str(log_path / "error.log"),
                "when": "midnight",
                "interval": 1,
                "backupCount": log_max_days,
                "encoding": "utf-8",
            },
        },
        "loggers": {
            "": {  # 根日志配置由各模块的日志记录器继承。
                "handlers": ["console", "app_file", "error_file"],
                "level": log_level,
                "propagate": True,
            },
            "uvicorn": {
                "handlers": ["console", "app_file", "error_file"],
                "level": log_level,
                "propagate": False,
            },
            "uvicorn.access": {
                "handlers": ["console", "app_file", "error_file"],
                "level": log_level,
                "propagate": False,
            },
            "uvicorn.error": {
                "handlers": ["console", "app_file", "error_file"],
                "level": log_level,
                "propagate": False,
            },
            # 降低 FAISS 加载时的指令集探测日志级别。
            "faiss.loader": {
                "handlers": ["console", "app_file", "error_file"],
                "level": "WARNING",
                "propagate": False,
            },
            "faiss": {
                "handlers": ["console", "app_file", "error_file"],
                "level": "WARNING",
                "propagate": False,
            },
        },
    }


def setup_logging(
    log_dir: Optional[str] = None,
    log_level: Optional[str] = None,
    log_max_days: Optional[int] = None,
) -> None:
    """首次调用时加载日志配置。应用和命令行入口共用同一组处理器。"""
    global _initialized
    if _initialized:
        return

    log_dir, log_level, log_max_days = _resolve_defaults(
        log_dir, log_level, log_max_days
    )
    config = _build_log_config(log_dir, log_level, log_max_days)
    logging.config.dictConfig(config)
    _initialized = True


def get_uvicorn_log_config(
    log_dir: Optional[str] = None,
    log_level: Optional[str] = None,
    log_max_days: Optional[int] = None,
) -> dict:
    """生成 Uvicorn 日志配置，使启动、访问和错误日志共用应用的输出位置与格式。"""
    log_dir, log_level, log_max_days = _resolve_defaults(
        log_dir, log_level, log_max_days
    )
    return _build_log_config(log_dir, log_level, log_max_days)


def add_logger_daily_file(
    logger_name: str,
    log_path: str,
    log_level: Optional[str] = None,
) -> None:
    """为指定日志记录器增加独立的按日轮转文件，日志级别与保留天数默认取自应用配置。"""
    from logging.handlers import TimedRotatingFileHandler

    from backend.config.config import LOG_LEVEL, LOG_MAX_DAYS

    level = log_level or LOG_LEVEL

    handler = TimedRotatingFileHandler(
        filename=log_path,
        when="midnight",
        interval=1,
        backupCount=LOG_MAX_DAYS,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(
        RedactingFormatter(STANDARD_FORMAT, datefmt=STANDARD_DATE_FORMAT)
    )

    logger = logging.getLogger(logger_name)
    logger.addHandler(handler)
