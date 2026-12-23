#!/usr/bin/env python3
"""统一版本同步脚本。

项目根目录的 `VERSION` 文件是版本号的唯一来源（Single Source of Truth）。
本脚本将版本号同步到：
  - backend/pyproject.toml  (Poetry 工程 version)
  - frontend/package.json    (Node 工程 version)
  - frontend/package-lock.json (lockfile version)

用法：
    python scripts/sync_version.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_version() -> str:
    version_file = ROOT / "VERSION"
    if not version_file.exists():
        sys.exit(f"[error] 未找到版本文件: {version_file}")
    return version_file.read_text(encoding="utf-8").strip()


def sync_pyproject(version: str) -> None:
    path = ROOT / "backend" / "pyproject.toml"
    if not path.exists():
        print(f"[skip] {path} 不存在")
        return
    text = path.read_text(encoding="utf-8")
    new_text, count = re.subn(
        r'(?m)^version\s*=\s*".*?"', f'version = "{version}"', text, count=1
    )
    if count:
        # newline="\n" 强制 LF，避免在 Windows 上被转成 CRLF 造成整文件 diff
        path.write_text(new_text, encoding="utf-8", newline="\n")
        print(f"[ok]   {path.relative_to(ROOT)} -> {version}")
    else:
        print(f"[skip] {path.relative_to(ROOT)} (未匹配到 version 字段)")


def sync_package_json(version: str) -> None:
    path = ROOT / "frontend" / "package.json"
    if not path.exists():
        print(f"[skip] {path} 不存在")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"[ok]   {path.relative_to(ROOT)} -> {version}")


def sync_package_lock(version: str) -> None:
    path = ROOT / "frontend" / "package-lock.json"
    if not path.exists():
        print(f"[skip] {path} 不存在")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    packages = data.get("packages")
    if isinstance(packages, dict) and isinstance(packages.get(""), dict):
        packages[""]["version"] = version
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"[ok]   {path.relative_to(ROOT)} -> {version}")


def main() -> int:
    version = read_version()
    print(f"当前版本: {version}")
    sync_pyproject(version)
    sync_package_json(version)
    sync_package_lock(version)
    print("同步完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
