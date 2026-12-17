"""统一版本读取。

版本号的唯一来源是项目根目录的 `VERSION` 文件，由 `scripts/sync_version.py`
同步到 `backend/pyproject.toml` 与 `frontend/package.json`，保证前后端同一版本。

本模块在运行时直接读取根目录 VERSION，作为兜底再回退到 pyproject 中的版本。
"""
from __future__ import annotations

from pathlib import Path

# backend/app/core/version.py -> parents[0]=core, [1]=app, [2]=backend, [3]=项目根目录
ROOT = Path(__file__).resolve().parents[3]


def get_version() -> str:
    # 每次读取最新文件内容，修改 VERSION 后无需重启即可在前端 / API 中生效
    version_file = ROOT / "VERSION"
    if version_file.exists():
        value = version_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    # 兜底：读取 pyproject 中的版本
    try:
        import tomllib

        data = tomllib.loads(
            (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
        )
        return data["tool"]["poetry"]["version"]
    except Exception:
        return "0.0.0"
