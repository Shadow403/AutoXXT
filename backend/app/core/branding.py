"""应用品牌配置：名称、副标题、描述、favicon 等由环境变量 / backend/.env 配置。

进程环境变量优先于 backend/.env（支持部署时通过容器/系统环境变量覆盖），.env 中未配置时
使用默认值。版本号仍以根目录 VERSION 为唯一来源；get_branding() 每次读取最新配置，
前端、API 文档和 OpenAPI info 都通过 /api/app-info 或服务端读取获得同一份品牌信息。
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

from app.core.version import get_version

ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT / "backend" / ".env"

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
    """读取品牌配置（.env 文件 + 进程环境变量覆盖），并附带最新版本号。"""
    data = dict(DEFAULT_BRANDING)
    try:
        file_values = dotenv_values(ENV_FILE, encoding="utf-8-sig") or {}
    except Exception:  # noqa: BLE001
        file_values = {}
    for key, env_key in _ENV_KEYS.items():
        value = os.getenv(env_key)
        if not value or not value.strip():
            value = file_values.get(env_key)
        if value and str(value).strip():
            data[key] = str(value).strip()
    data["version"] = get_version()
    return data
