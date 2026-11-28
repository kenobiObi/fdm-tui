"""Logging to a private rotating file (the terminal belongs to the interface)."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .constants import LOG_FILE


class _PrivateRotatingFileHandler(RotatingFileHandler):
    """Rotating log file that is only readable by its owner (mode 600)."""

    def _open(self):
        stream = super()._open()
        try:
            os.chmod(self.baseFilename, 0o600)
        except OSError:
            pass
        return stream


def setup_logging(log_file: Path = LOG_FILE, debug: bool = False) -> Path | None:
    """Send the application logs to `log_file`. Returns the path, or None if it is not writable.

    URLs are logged without credentials and query strings, and headers are never logged.
    """
    logger = logging.getLogger("fdm_tui")
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    try:
        log_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handler = _PrivateRotatingFileHandler(
            log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        logger.addHandler(logging.NullHandler())
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    logger.addHandler(handler)
    return log_file
