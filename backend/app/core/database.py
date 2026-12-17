"""数据库核心：SQLAlchemy 引擎、通用文档表与健康检查。

默认使用本地 SQLite（``backend/data/autoxxt.db``），通过 ``DATABASE_URL`` 可切换：

- SQLite:      ``sqlite:///./data/autoxxt.db``
- MySQL:       ``mysql+pymysql://user:pass@host:3306/autoxxt?charset=utf8mb4``
- PostgreSQL:  ``postgresql+pg8000://user:pass@host:5432/autoxxt``

所有业务实体的 JSON 文档保存在 ``autoxxt_documents`` 表（entity + doc_key + JSON data），
这样各数据库方言无需维护多套表结构，同时保留统一事务与跨进程一致性。
"""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.settings import get_settings
from app.models.db import Base, DocumentRow, TemplateBlob
from app.utils.logger import logger


_lock = threading.RLock()
_engine: Engine | None = None
_engine_url = ""
_SessionLocal: sessionmaker | None = None


def _default_sqlite_url() -> str:
    settings = get_settings()
    data_dir = Path(settings.data_dir)
    if not data_dir.is_absolute():
        data_dir = (Path.cwd() / data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = (data_dir / "autoxxt.db").resolve()
    return f"sqlite:///{db_path.as_posix()}"


def resolve_database_url() -> str:
    """读取 DATABASE_URL；未配置时使用本地 SQLite。相对 SQLite 路径按当前工作目录解析。"""
    raw = (get_settings().database_url or "").strip()
    if not raw:
        return _default_sqlite_url()
    if raw.startswith("sqlite:///") and raw != "sqlite:///:memory:":
        path_part = raw[len("sqlite:///"):]
        # 去掉可能的查询参数后判断绝对路径；Windows 盘符路径也按绝对路径处理
        path_only = path_part.split("?", 1)[0]
        if path_only and not Path(path_only).is_absolute():
            absolute = (Path.cwd() / path_only).resolve()
            suffix = "?" + path_part.split("?", 1)[1] if "?" in path_part else ""
            return f"sqlite:///{absolute.as_posix()}{suffix}"
    return raw


def _ensure_template_extra_columns(engine: Engine) -> None:
    """兼容已存在的数据库：为旧版 autoxxt_templates 表补上 role/source_objectid 列。"""
    try:
        from sqlalchemy import inspect

        inspector = inspect(engine)
        if "autoxxt_templates" not in inspector.get_table_names():
            return
        existing = {col["name"] for col in inspector.get_columns("autoxxt_templates")}
        statements: list[str] = []
        added: list[str] = []
        if "role" not in existing:
            statements.append(
                "ALTER TABLE autoxxt_templates ADD COLUMN role VARCHAR(24) DEFAULT 'template'"
            )
            added.append("role")
        if "source_objectid" not in existing:
            statements.append(
                "ALTER TABLE autoxxt_templates ADD COLUMN source_objectid VARCHAR(128) DEFAULT ''"
            )
            added.append("source_objectid")
        if "owner_uid" not in existing:
            statements.append(
                "ALTER TABLE autoxxt_templates ADD COLUMN owner_uid VARCHAR(64) DEFAULT ''"
            )
            added.append("owner_uid")
        if statements:
            with engine.begin() as conn:
                for stmt in statements:
                    conn.execute(text(stmt))
            logger.info("数据库迁移：已为 autoxxt_templates 补充列 {}", ", ".join(added))
    except Exception as exc:  # noqa: BLE001
        logger.warning("autoxxt_templates 列迁移失败：{}", exc)


def mask_database_url(url: str | None = None) -> str:
    from sqlalchemy.engine.url import make_url

    try:
        return make_url(url or resolve_database_url()).render_as_string(hide_password=True)
    except Exception:  # noqa: BLE001
        return "<unparseable database url>"


def _install_sqlite_pragmas(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:  # noqa: ANN202
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA foreign_keys=ON")
            # 内存保存临时表/排序缓冲：避免系统临时目录不可写时 SQLite 报
            # "unable to open database file"（例如读取包含大 BLOB 的列表查询）
            cursor.execute("PRAGMA temp_store=MEMORY")
        except Exception:  # noqa: BLE001
            pass
        finally:
            cursor.close()


def get_engine() -> Engine:
    global _engine, _engine_url, _SessionLocal
    with _lock:
        if _engine is not None and _engine_url == resolve_database_url():
            return _engine
        if _engine is not None:
            try:
                _engine.dispose()
            except Exception:  # noqa: BLE001
                pass
        url = resolve_database_url()
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
            if ":memory:" in url:
                kwargs["poolclass"] = StaticPool
        elif url.startswith("mysql"):
            kwargs["connect_args"] = {"charset": "utf8mb4"}
            kwargs["pool_recycle"] = 1800
        elif url.startswith("postgresql"):
            kwargs["pool_recycle"] = 1800
        engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            _install_sqlite_pragmas(engine)
        Base.metadata.create_all(engine)
        _ensure_template_extra_columns(engine)
        _engine = engine
        _engine_url = url
        _SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
        try:
            from sqlalchemy.engine.url import make_url

            logger.info("数据库已初始化：{}", make_url(url).render_as_string(hide_password=True))
        except Exception:  # noqa: BLE001
            logger.info("数据库已初始化")
        return engine


def get_session() -> Any:
    """返回一个新的 SQLAlchemy Session（由调用方 close/上下文管理）。"""
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal()


def reset_database_engine() -> None:
    """供测试/热切换配置使用：释放引擎，下次访问按最新设置重建。"""
    global _engine, _engine_url, _SessionLocal
    with _lock:
        if _engine is not None:
            try:
                _engine.dispose()
            except Exception:  # noqa: BLE001
                pass
        _engine = None
        _engine_url = ""
        _SessionLocal = None


def with_db_retry(func, *, retries: int = 4, base_delay: float = 0.1):
    """对 SQLite 短暂 locked 错误做重试；其他数据库错误直接抛出。"""
    import time

    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            return func()
        except OperationalError as exc:
            last_error = exc
            message = str(exc).lower()
            if "locked" not in message and "busy" not in message:
                raise
            time.sleep(base_delay * (attempt + 1))
    if last_error is not None:
        raise last_error
    return None


def database_health() -> dict[str, Any]:
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"ok": True, "dialect": engine.dialect.name}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def database_counts() -> dict[str, int]:
    from app.core.storage import STORES

    result: dict[str, int] = {}
    try:
        with get_session() as session:
            for name in STORES:
                rows = session.execute(
                    select(DocumentRow.entity, DocumentRow.doc_key).where(DocumentRow.entity == name)
                ).all()
                result[name] = len(rows)
    except Exception:  # noqa: BLE001
        return result
    return result
