"""Structured logging: one JSON object per line, for the app and for uvicorn."""

from __future__ import annotations

import json
import logging
from logging.config import dictConfig
from typing import Any

# Uvicorn's access logger formats '%s - "%s %s HTTP/%s" %d' with these arguments.
_ACCESS_FIELDS = ("client", "method", "path", "httpVersion", "status")

# Uvicorn configures these loggers itself (own handlers, no propagation) before
# it imports the app, so they have to be taken over by name.
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class JsonFormatter(logging.Formatter):
    """Format a record as a single line of JSON.

    The message is escaped by ``json.dumps``, so quotes, backslashes and
    newlines in it (or in a traceback) cannot break the line.
    """

    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        args = record.args
        if record.name == "uvicorn.access" and isinstance(args, tuple) and len(args) == 5:
            data.update(zip(_ACCESS_FIELDS, args, strict=True))
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, default=str)


def configure_logging() -> None:
    handler = {"handlers": ["default"], "level": "INFO", "propagate": False}
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"json": {"()": JsonFormatter}},
            "handlers": {"default": {"class": "logging.StreamHandler", "formatter": "json"}},
            "loggers": {name: dict(handler) for name in _UVICORN_LOGGERS},
            "root": {"handlers": ["default"], "level": "INFO"},
        }
    )
