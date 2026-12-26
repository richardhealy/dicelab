"""Structured logging: every line the service writes is one JSON object."""

from __future__ import annotations

import json
import logging
import socket
import subprocess
import sys
import time
import urllib.request
from typing import Any

import pytest

from dicelab.api.logging import JsonFormatter, configure_logging


def _record(msg: str, *args: object, name: str = "dicelab", exc: bool = False) -> logging.LogRecord:
    exc_info = None
    if exc:
        try:
            raise ValueError("boom")
        except ValueError:
            exc_info = sys.exc_info()
    return logging.LogRecord(name, logging.INFO, __file__, 1, msg, args, exc_info)


def test_message_with_quotes_and_newlines_is_valid_json() -> None:
    line = JsonFormatter().format(_record('he said "hi"\nthen left'))
    assert "\n" not in line
    assert json.loads(line) == {
        "level": "INFO",
        "logger": "dicelab",
        "msg": 'he said "hi"\nthen left',
    }


def test_exception_is_kept_on_the_same_line() -> None:
    line = JsonFormatter().format(_record("failed", exc=True))
    assert "\n" not in line
    data = json.loads(line)
    assert data["msg"] == "failed"
    assert "ValueError: boom" in data["exc"]


def test_access_line_gets_request_fields() -> None:
    record = _record(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "POST",
        "/roll",
        "1.1",
        422,
        name="uvicorn.access",
    )
    data = json.loads(JsonFormatter().format(record))
    assert data["msg"] == '127.0.0.1:5000 - "POST /roll HTTP/1.1" 422'
    assert data["client"] == "127.0.0.1:5000"
    assert data["method"] == "POST"
    assert data["path"] == "/roll"
    assert data["status"] == 422


@pytest.mark.parametrize("name", ["uvicorn", "uvicorn.error", "uvicorn.access"])
def test_uvicorn_loggers_use_the_json_handler(name: str) -> None:
    configure_logging()
    logger = logging.getLogger(name)
    assert logger.handlers, f"{name} has no handler of its own"
    assert all(isinstance(h.formatter, JsonFormatter) for h in logger.handlers)
    assert logger.propagate is False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def _post(url: str, body: dict[str, Any]) -> int:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        status: int = resp.status
        return status


def test_real_uvicorn_run_writes_only_json_lines() -> None:
    """Uvicorn sets up its own logging before importing the app, so check a real run."""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "dicelab.api.app:app", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 20
        while True:
            try:
                urllib.request.urlopen(f"{base}/healthz", timeout=1).close()
                break
            except OSError:
                if time.monotonic() > deadline or proc.poll() is not None:
                    raise
                time.sleep(0.1)
        assert _post(f"{base}/roll", {"expression": "4d6dl1", "seed": 1}) == 200
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=10)

    lines = [line for line in (out + err).splitlines() if line.strip()]
    assert lines
    records = [json.loads(line) for line in lines]
    rolls = [r for r in records if r.get("path") == "/roll"]
    assert len(rolls) == 1
    assert rolls[0]["logger"] == "uvicorn.access"
    assert rolls[0]["status"] == 200
