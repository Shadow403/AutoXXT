"""数据库管理小工具。

用法（在 backend 目录或任意目录执行）：
    python scripts/db_admin.py status
    python scripts/db_admin.py migrate        # 只导入数据库缺失的旧 JSON 记录
    python scripts/db_admin.py sync-json      # 用旧 data/*.json 强制覆盖同步到数据库

环境变量（或 backend/.env）：
    DATABASE_URL=sqlite:///./data/autoxxt.db
    DATABASE_URL=mysql+pymysql://user:pass@127.0.0.1:3306/autoxxt?charset=utf8mb4
    DATABASE_URL=postgresql+pg8000://user:pass@127.0.0.1:5432/autoxxt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from app.core.storage import migrate_json_files_to_database, storage_status  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="AUTOXXT 数据库管理工具")
    parser.add_argument("command", choices=["status", "migrate", "sync-json"])
    args = parser.parse_args()
    if args.command == "status":
        print(json.dumps(storage_status(), ensure_ascii=False, indent=2, default=str))
        return
    if args.command == "migrate":
        # 导入 app.core.storage 时自动迁移可能已完成；再调用只补缺失 key 不会重复
        print(json.dumps(migrate_json_files_to_database(), ensure_ascii=False))
        print(json.dumps(storage_status(), ensure_ascii=False, indent=2, default=str))
        return
    if args.command == "sync-json":
        print(json.dumps(migrate_json_files_to_database(force=True), ensure_ascii=False))
        print(json.dumps(storage_status(), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
