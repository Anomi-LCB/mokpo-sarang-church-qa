from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from core.config import get_data_dir

_CONFIGURED = False


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure rotating UTF-8 structured log handler for LEXIA server (idempotent)."""
    global _CONFIGURED
    root_logger = logging.getLogger("lexia")
    if _CONFIGURED:
        return root_logger

    root_logger.setLevel(level)
    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    try:
        log_dir = get_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            str(log_dir / "lexia.log"),
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        root_logger.addHandler(fh)
    except OSError:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root_logger.addHandler(sh)

    root_logger.propagate = False
    _CONFIGURED = True
    return root_logger
