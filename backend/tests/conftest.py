"""pytest 全局配置：测试使用内存 SQLite，关闭旧 JSON 自动迁移与 Redis。"""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("AUTO_MIGRATE_JSON", "false")
os.environ.setdefault("REDIS_URL", "")
