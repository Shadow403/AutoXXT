"""统一日志格式：uvicorn 启动/访问日志与 loguru 应用日志必须保持同一行格式。"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
LINE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \| "
    r"(INFO|WARNING|ERROR|DEBUG|CRITICAL)\s+\| .+?:\S+ - .+$"
)


def test_uvicorn_and_app_logs_share_one_format() -> None:
    code = (
        "import logging\n"
        "from app.utils.logger import logger\n"
        "logging.getLogger('uvicorn.access').info("
        "'%s - \"%s %s HTTP/%s\" %d', '127.0.0.1:1234', 'GET', '/api/health', '1.1', 200)\n"
        "logging.getLogger('uvicorn.error').info('Started server process [123]')\n"
        "logger.info('应用日志 {}', 'ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [
        ANSI_RE.sub("", line).strip()
        for line in proc.stderr.splitlines()
        if ANSI_RE.sub("", line).strip()
    ]
    assert len(lines) >= 3, lines
    for line in lines:
        assert LINE_RE.match(line), f"日志格式未统一：{line!r}"
    assert any("127.0.0.1:1234" in line and "GET /api/health HTTP/1.1" in line and "200" in line for line in lines)
    assert any("Started server process [123]" in line and "uvicorn.error" in line for line in lines)
    assert any("应用日志 ok" in line for line in lines)
    # 原 uvicorn 纯标准 logging 格式（INFO:     ...）不应再出现
    assert not any(line.startswith("INFO:") for line in lines)
