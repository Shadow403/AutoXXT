"""数据库存储层。

所有业务实体（会话 / 作业 / 任务 / 报告 / 通知 / 配置）都持久化到 SQLAlchemy 数据库：
- 本地默认 SQLite（``backend/data/autoxxt.db``）；
- 线上可配置 MySQL / PostgreSQL（见 ``DATABASE_URL``）；
- 配置 ``REDIS_URL`` 后启用 Redis 读穿/写穿缓存，Redis 不可用自动降级数据库。

同时保留旧 JSON 文件导入能力：首次切换到数据库时会自动把 ``data/<entity>/*.json``
导入空数据库中对应缺失的记录；旧文件不删除，作为备份保留。
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select

from app.core.database import (
    DocumentRow,
    TemplateBlob,
    database_health,
    get_engine,
    get_session,
    mask_database_url,
    resolve_database_url,
    with_db_retry,
)
from app.core.redis_cache import cache_delete, cache_get, cache_set, cache_status
from app.core.settings import get_settings
from app.utils.logger import logger


class DatabaseStore:
    """基于数据库的 JSON 文档存储，保持原有 ``load/save/delete/keys`` API。"""

    def __init__(self, name: str) -> None:
        self.name = name
        get_engine()  # 提前建表并初始化连接

    @staticmethod
    def _safe_key(key: Any) -> str:
        # 允许冒号用于逻辑命名空间
        safe = "".join(c for c in str(key) if c.isalnum() or c in "-_:")
        if not safe:
            raise ValueError("store key 非法")
        return safe[:255]

    def save(self, key: str, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            raise TypeError("DatabaseStore.save 只接受 dict 数据")
        safe = self._safe_key(key)
        # 保证写入数据库的内容与之后读出来的一致（JSON 可序列化）
        json.dumps(data, ensure_ascii=False)
        get_engine()
        http_payload = data

        def _do_save() -> None:
            with get_session() as session:
                session.merge(
                    DocumentRow(entity=self.name, doc_key=safe, data=http_payload)
                )
                session.commit()

        with_db_retry(_do_save)
        cache_set(self.name, safe, http_payload)

    def load(self, key: str) -> dict[str, Any] | None:
        safe = self._safe_key(key)
        cached = cache_get(self.name, safe)
        if cached is not None:
            return cached

        def _do_load() -> dict[str, Any] | None:
            with get_session() as session:
                row = session.get(DocumentRow, (self.name, safe))
                if row is None:
                    return None
                return row.data if isinstance(row.data, dict) else None

        data = with_db_retry(_do_load)
        if data is not None:
            cache_set(self.name, safe, data)
        return data if isinstance(data, dict) else None

    def delete(self, key: str) -> None:
        safe = self._safe_key(key)

        def _do_delete() -> None:
            with get_session() as session:
                session.execute(
                    sa_delete(DocumentRow).where(
                        DocumentRow.entity == self.name, DocumentRow.doc_key == safe
                    )
                )
                session.commit()

        with_db_retry(_do_delete)
        cache_delete(self.name, safe)

    def keys(self) -> list[str]:
        def _do_keys() -> list[str]:
            with get_session() as session:
                return list(
                    session.scalars(
                        select(DocumentRow.doc_key)
                        .where(DocumentRow.entity == self.name)
                        .order_by(DocumentRow.doc_key)
                    ).all()
                )

        return list(with_db_retry(_do_keys) or [])

    def count(self) -> int:
        def _do_count() -> int:
            with get_session() as session:
                return int(
                    session.scalar(
                        select(func.count())
                        .select_from(DocumentRow)
                        .where(DocumentRow.entity == self.name)
                    )
                    or 0
                )

        return int(with_db_retry(_do_count) or 0)

    def for_user(self, uid: str) -> "UserScopedStore":
        """返回按学习通账号 uid 隔离的文档命名空间。"""
        return UserScopedStore(self, uid)


LEGACY_UID = "legacy"


def normalize_owner_uid(uid: Any) -> str:
    """学习通账号 uid 作为用户文档归属主键；只保留安全字符。"""
    value = "".join(c for c in str(uid or "").strip() if c.isalnum() or c in "-_")
    return value or LEGACY_UID


class UserScopedStore:
    """按学习通 uid 隔离的文档存储视图。

    物理键：``{uid}__{logical_key}``；对上层暴露原始 logical_key，
    keys/load/save/delete/count 全部只在当前 uid 命名空间内生效，避免跨账号混用。
    """

    def __init__(self, base: DatabaseStore, uid: str) -> None:
        self.base = base
        self.uid = normalize_owner_uid(uid)
        self.prefix = f"{self.uid}__"

    def _full(self, key: Any) -> str:
        return self.prefix + self.base._safe_key(key)

    def load(self, key: str) -> dict[str, Any] | None:
        return self.base.load(self._full(key))

    def save(self, key: str, data: dict[str, Any]) -> None:
        self.base.save(self._full(key), data)

    def delete(self, key: str) -> None:
        self.base.delete(self._full(key))

    def keys(self) -> list[str]:
        return [
            key[len(self.prefix):]
            for key in self.base.keys()
            if key.startswith(self.prefix)
        ]

    def count(self) -> int:
        return len(self.keys())


# 兼容原有命名（原实现为 JsonStore）
JsonStore = DatabaseStore

sessions_store = DatabaseStore("sessions")
tasks_store = DatabaseStore("tasks")
reports_store = DatabaseStore("reports")
assignments_store = DatabaseStore("assignments")
notices_store = DatabaseStore("notices")
config_store = DatabaseStore("config")
token_usage_store = DatabaseStore("token_usage")

STORES: dict[str, DatabaseStore] = {
    "sessions": sessions_store,
    "tasks": tasks_store,
    "reports": reports_store,
    "assignments": assignments_store,
    "notices": notices_store,
    "config": config_store,
    "token_usage": token_usage_store,
}

_migration_lock = threading.Lock()
_migration_done = False


def migrate_json_files_to_database(force: bool = False) -> dict[str, int]:
    """把旧 ``data/<entity>/*.json`` 中数据库尚不存在的记录导入数据库。

    - 默认只补缺失 key，不覆盖数据库中已有数据；``force=True`` 时才用 JSON 强制覆盖；
    - 旧 JSON 文件保留作为备份，不做删除；
    - 可通过 ``AUTO_MIGRATE_JSON=false`` 关闭。
    """
    global _migration_done
    with _migration_lock:
        if _migration_done and not force:
            return {}
        _migration_done = True
        settings = get_settings()
        if not settings.auto_migrate_json:
            return {}
        base = Path(settings.data_dir)
        if not base.is_absolute():
            base = (Path.cwd() / base).resolve()
        result: dict[str, int] = {}
        for name, store in STORES.items():
            folder = base / name
            imported = 0
            if folder.is_dir():
                try:
                    existing = set(store.keys())
                except Exception as exc:  # noqa: BLE001
                    logger.warning("读取数据库 {} 现有 keys 失败：{}", name, exc)
                    existing = set()
                for path in sorted(folder.glob("*.json")):
                    if not force and path.stem in existing:
                        continue
                    try:
                        data = json.loads(path.read_text(encoding="utf-8"))
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("跳过损坏的 JSON 备份 {}：{}", path, exc)
                        continue
                    if not isinstance(data, dict):
                        continue
                    try:
                        store.save(path.stem, data)
                        imported += 1
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("导入 {} 到数据库失败：{}", path, exc)
            result[name] = imported
        return result


def template_count(uid: str | None = None) -> int:
    def _do_count() -> int:
        with get_session() as session:
            stmt = select(func.count()).select_from(TemplateBlob)
            if uid:
                stmt = stmt.where(TemplateBlob.owner_uid == normalize_owner_uid(uid))
            return int(session.scalar(stmt) or 0)

    try:
        return int(with_db_retry(_do_count) or 0)
    except Exception:  # noqa: BLE001
        return 0


def storage_status(uid: str | None = None) -> dict[str, Any]:
    """给设置页与运维排查用的存储状态（不暴露密码）。"""
    url = resolve_database_url()
    try:
        from sqlalchemy.engine.url import make_url

        parsed = make_url(url)
        backend = parsed.get_backend_name()
        dialect = parsed.drivername
    except Exception:  # noqa: BLE001
        backend = "unknown"
        dialect = "unknown"
    return {
        "database": {
            "backend": backend,
            "dialect": dialect,
            "url": mask_database_url(url),
            "healthy": database_health(),
        },
        "redis": cache_status(),
        "collections": {
            name: (store.for_user(uid).count() if uid else store.count())
            for name, store in STORES.items()
        },
        "templates": template_count(uid),
        "scope": normalize_owner_uid(uid) if uid else "global",
    }


_legacy_user_migration_done = False
_legacy_migration_lock = threading.Lock()


def _legacy_owner_uid() -> str:
    """确定旧单用户数据归属：env > 旧全局 student_profile.uid > 首个已登录会话 > legacy。"""
    env_uid = os.environ.get("LEGACY_DATA_OWNER_UID", "").strip()
    if env_uid:
        return normalize_owner_uid(env_uid)
    try:
        raw = config_store.load("student_profile")
        if isinstance(raw, dict) and str(raw.get("uid") or "").strip():
            return normalize_owner_uid(raw.get("uid"))
    except Exception:  # noqa: BLE001
        pass
    try:
        for sid in sorted(sessions_store.keys()):
            sess = sessions_store.load(sid) or {}
            if sess.get("confirmed") and str(sess.get("uid") or "").strip():
                return normalize_owner_uid(sess.get("uid"))
    except Exception:  # noqa: BLE001
        pass
    return LEGACY_UID


def _remote_cache_owners(prefix: str, id_field: str) -> dict[str, set[str]]:
    """按 remote_cache 的 token 缓存反推旧 assignments/notices 的账号归属。"""
    owners: dict[str, set[str]] = {}
    try:
        remote_store = DatabaseStore("remote_cache")
        session_keys = sessions_store.keys()
    except Exception:  # noqa: BLE001
        return owners
    for sid in session_keys:
        sess = sessions_store.load(sid) or {}
        uid = normalize_owner_uid(sess.get("uid")) if str(sess.get("uid") or "").strip() else ""
        if not uid:
            continue
        rec = remote_store.load(f"{prefix}{sid}") or {}
        items = rec.get("data") if isinstance(rec, dict) else None
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            key = str(item.get(id_field) or "").strip()
            if key:
                owners.setdefault(key, set()).add(uid)
    return owners


def migrate_legacy_user_data(force: bool = False) -> None:
    """把旧版全局文档/资料迁移到学习通账号命名空间（幂等，不删除旧记录作备份）。

    - tasks/reports/config：全部归属于旧账号（student_profile.uid）。
    - assignments/notices：按各 token 的 remote_cache 列表反推 uid，避免把新账号数据误归旧账号。
    - templates：为旧记录补 owner_uid=旧账号。
    """
    global _legacy_user_migration_done
    with _legacy_migration_lock:
        if _legacy_user_migration_done and not force:
            return
        _legacy_user_migration_done = True
    owner = _legacy_owner_uid()
    try:
        for entity, store in STORES.items():
            if entity == "sessions":
                continue
            try:
                keys = store.keys()
            except Exception:  # noqa: BLE001
                continue
            for key in keys:
                # 已带用户命名空间的不重复迁移
                if "__" in key or key.startswith("u_"):
                    continue
                try:
                    data = store.load(key)
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(data, dict):
                    continue
                if entity in {"assignments", "notices"}:
                    prefix = "assignments__" if entity == "assignments" else "notices__"
                    id_field = "assignment_id" if entity == "assignments" else "notice_id"
                    id_value = str(data.get(id_field) or key).strip()
                    owners = _remote_cache_owners(prefix, id_field).get(id_value) or {owner}
                    for uid in owners:
                        target = store.for_user(uid)
                        if target.load(key) is None:
                            target.save(key, data)
                else:
                    target = store.for_user(owner)
                    if target.load(key) is None:
                        target.save(key, data)
        # 旧模板归属旧账号（owner_uid 为空视为旧数据）
        try:
            from sqlalchemy import update as sa_update

            with get_session() as session:
                session.execute(
                    sa_update(TemplateBlob)
                    .where(TemplateBlob.owner_uid == "")
                    .values(owner_uid=owner)
                )
                session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.warning("迁移旧模板 owner_uid 失败：{}", exc)
        logger.info("多用户数据迁移完成：旧数据归属 uid={}", owner)
    except Exception as exc:  # noqa: BLE001
        logger.warning("多用户数据迁移失败：{}", exc)


# 应用启动导入时自动把旧 JSON 文件数据迁移进数据库（仅空数据库缺少的 key）
try:
    migrate_json_files_to_database()
except Exception as _exc:  # noqa: BLE001
    logger.warning("自动导入旧 JSON 数据到数据库失败：{}", _exc)

try:
    migrate_legacy_user_data()
except Exception as _exc:  # noqa: BLE001
    logger.warning("旧单用户数据按账号迁移失败：{}", _exc)
