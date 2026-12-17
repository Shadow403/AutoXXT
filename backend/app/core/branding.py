"""应用品牌配置：名称、副标题、描述、favicon 等可由根目录 branding.json 修改。

版本号仍以根目录 VERSION 为唯一来源；get_branding() 每次读取最新配置，
前端、API 文档和 OpenAPI info 都通过 /api/app-info 或服务端读取获得同一份品牌信息。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from app.core.version import get_version

ROOT = Path(__file__).resolve().parents[3]
BRANDING_FILE = ROOT / "branding.json"

DEFAULT_BRANDING: dict[str, str] = {
    "name": "AUTOXXT",
    "subtitle": "AI 作业工作台",
    "description": "学习通作业 AI 自动代做与报告系统",
    "favicon": "/api/docs/static/app-favicon.svg",
    "docs_favicon": "/api/docs/static/favicon.svg",
}
_ENV_KEYS = {
    "name": "APP_NAME",
    "subtitle": "APP_SUBTITLE",
    "description": "APP_DESCRIPTION",
    "favicon": "APP_FAVICON",
    "docs_favicon": "APP_DOCS_FAVICON",
}


def get_branding() -> dict[str, str]:
    """读取品牌配置（branding.json + 环境变量覆盖），并附带最新版本号。"""
    data = dict(DEFAULT_BRANDING)
    try:
        loaded = json.loads(BRANDING_FILE.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            for key in DEFAULT_BRANDING:
                value = loaded.get(key)
                if isinstance(value, str) and value.strip():
                    data[key] = value.strip()
    except Exception:  # noqa: BLE001
        pass
    for key, env_key in _ENV_KEYS.items():
        value = os.getenv(env_key)
        if value and value.strip():
            data[key] = value.strip()
    data["version"] = get_version()
    return data
