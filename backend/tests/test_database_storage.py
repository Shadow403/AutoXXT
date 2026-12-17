"""数据库存储层测试：CRUD、旧 JSON 导入、三种数据库方言 DDL、Redis 未配置降级。"""
from __future__ import annotations

import json

from sqlalchemy.dialects import mysql, postgresql, sqlite
from sqlalchemy.schema import CreateTable

from app.core import storage
from app.core.database import DocumentRow, TemplateBlob
from app.core.redis_cache import cache_status
from app.core.storage import DatabaseStore, storage_status


def test_database_store_crud_roundtrip() -> None:
    store = DatabaseStore("pytest_entity")
    try:
        data = {"title": "中文标题", "nested": {"a": [1, 2, 3]}, "flag": True}
        store.save("doc-1", data)
        assert store.load("doc-1") == data
        assert "doc-1" in store.keys()
        assert store.count() >= 1
        store.save("doc-1", {"title": "更新后"})
        assert store.load("doc-1") == {"title": "更新后"}
        store.delete("doc-1")
        assert store.load("doc-1") is None
    finally:
        store.delete("doc-1")


def test_dialect_ddl_for_sqlite_mysql_postgresql() -> None:
    for dialect in (sqlite.dialect(), mysql.dialect(), postgresql.dialect()):
        ddl = str(CreateTable(DocumentRow.__table__).compile(dialect=dialect))
        assert "autoxxt_documents" in ddl
        assert "data" in ddl
    mysql_tpl = str(CreateTable(TemplateBlob.__table__).compile(dialect=mysql.dialect()))
    assert "LONGBLOB" in mysql_tpl
    assert "LONGTEXT" in mysql_tpl
    pg_tpl = str(CreateTable(TemplateBlob.__table__).compile(dialect=postgresql.dialect()))
    assert "BYTEA" in pg_tpl


def test_json_files_import_into_empty_db(tmp_path, monkeypatch) -> None:
    store = DatabaseStore("pytest_migration")
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "global.json").write_text(
        json.dumps({"auto_submit": True, "note": "中文内容"}, ensure_ascii=False),
        encoding="utf-8",
    )

    class DummySettings:
        data_dir = str(tmp_path)
        auto_migrate_json = True

    monkeypatch.setattr(storage, "STORES", {"config": store})
    monkeypatch.setattr(storage, "get_settings", lambda: DummySettings())
    monkeypatch.setattr(storage, "_migration_done", False)
    try:
        store.save("global", {"auto_submit": False})
        result = storage.migrate_json_files_to_database()
        # 数据库已有同名 key 时不会被旧 JSON 覆盖
        assert result["config"] == 0
        assert store.load("global") == {"auto_submit": False}

        store.delete("global")
        monkeypatch.setattr(storage, "_migration_done", False)
        result = storage.migrate_json_files_to_database()
        assert result["config"] == 1
        assert store.load("global") == {"auto_submit": True, "note": "中文内容"}
    finally:
        store.delete("global")


def test_storage_status_reports_sqlite_and_counts() -> None:
    status = storage_status()
    assert status["database"]["backend"] == "sqlite"
    assert status["database"]["healthy"]["ok"] is True
    assert "tasks" in status["collections"]
    assert "templates" in status


def test_redis_cache_disabled_without_url() -> None:
    info = cache_status()
    assert info["enabled"] is False
