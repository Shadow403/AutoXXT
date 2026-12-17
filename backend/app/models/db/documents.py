"""通用业务文档表：按 entity + doc_key 存储 JSON 文档。

多用户数据通过 ``UserScopedStore`` 使用 ``{uid}__{logical_key}`` 命名空间写入，
确保每个学习通账号的数据互不可见；sessions 仍按 token 全局存储。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.db.base import Base


class DocumentRow(Base):
    """通用业务文档：一个 entity 对应一类数据（sessions/tasks/reports/...）。"""

    __tablename__ = "autoxxt_documents"

    entity: Mapped[str] = mapped_column(String(32), primary_key=True)
    doc_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False,
    )
