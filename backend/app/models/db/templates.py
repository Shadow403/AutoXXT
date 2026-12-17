"""学生上传的作业资料（模板/示例/参考资料）原文件与抽取文本。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, LargeBinary, String, Text
from sqlalchemy.dialects.mysql import LONGBLOB, LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.db.base import Base


class TemplateBlob(Base):
    """学生上传的模板文件（原文件字节 + 元数据 + 抽取文本），按学习通 uid 隔离。"""

    __tablename__ = "autoxxt_templates"

    template_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_uid: Mapped[str] = mapped_column(String(64), index=True, default="legacy", nullable=False)
    assignment_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    size: Mapped[int] = mapped_column(default=0)
    content: Mapped[bytes] = mapped_column(
        LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False
    )
    extracted_text: Mapped[str] = mapped_column(
        Text().with_variant(LONGTEXT(), "mysql"), default=""
    )
    # 资料用途：template（模板）/ example（示例）/ reference（参考资料）
    role: Mapped[str] = mapped_column(String(24), default="template")
    # 来源附件 objectid（从学习通附件导入时记录，便于更新用途/避免重复导入）
    source_objectid: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
