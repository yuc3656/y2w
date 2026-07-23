"""文档库数据模型"""

import enum
import os as _os
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    BigInteger, Boolean, DateTime, Enum, Integer, JSON, String, Text, UniqueConstraint, func
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class ReviewStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReviewType(str, enum.Enum):
    AI = "ai"
    MANUAL = "manual"


class TitleType(str, enum.Enum):
    SMART = "smart"
    ORIGINAL = "original"
    CUSTOM = "custom"


def _cover_to_url(path: str | None) -> str | None:
    """将本地封面绝对路径转为前端可访问的相对 URL"""
    if not path:
        return None
    try:
        from app.config import settings
        covers_base = str(settings.storage.covers_dir)
        rel = _os.path.relpath(path, covers_base).replace("\\", "/")
        return f"/api/documents/covers/{rel}"
    except Exception:
        return path


class DocLibrary(Base):
    """文档库"""
    __tablename__ = "doc_library"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="创建者")
    title: Mapped[str] = mapped_column(String(128), nullable=False, comment="标题")
    description: Mapped[str | None] = mapped_column(String(512), comment="描述")
    cover_path: Mapped[str | None] = mapped_column(String(512), comment="封面路径（本地）")
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否公开")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否置顶")
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime, comment="最后一次置顶时间")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, comment="手动拖拽排序权重")
    doc_count: Mapped[int] = mapped_column(Integer, default=0, comment="文档数量缓存")
    review_status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus), default=ReviewStatus.PENDING, comment="审核状态"
    )
    review_reason: Mapped[str | None] = mapped_column(String(256), comment="审核不通过原因")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, comment="软删除标记")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self, include_owner: bool = False) -> dict:
        result = {
            "id": self.id,
            "user_no": self.user_no,
            "title": self.title,
            "description": self.description,
            "cover_path": _cover_to_url(self.cover_path),
            "is_public": self.is_public,
            "is_pinned": self.is_pinned,
            "pinned_at": self.pinned_at.isoformat() if self.pinned_at else None,
            "sort_order": self.sort_order,
            "doc_count": self.doc_count,
            "review_status": self.review_status.value if self.review_status else None,
            "review_reason": self.review_reason,
            "is_deleted": self.is_deleted,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_owner:
            from app.models.user import SysUser
            # filled by caller
        return result


class DocItem(Base):
    """文档条目"""
    __tablename__ = "doc_item"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    library_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="所属文档库")
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联转写任务ID")
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="添加者")
    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="文档标题")
    title_type: Mapped[TitleType] = mapped_column(
        Enum(TitleType), default=TitleType.SMART, comment="标题来源"
    )
    description: Mapped[str | None] = mapped_column(String(512), comment="描述")
    cover_path: Mapped[str | None] = mapped_column(String(512), comment="封面路径")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否置顶")
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime, comment="最后一次置顶时间")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, comment="排序权重")
    embedding: Mapped[dict | None] = mapped_column(JSON, comment="向量字段（预留）")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "library_id": self.library_id,
            "task_id": self.task_id,
            "user_no": self.user_no,
            "title": self.title,
            "title_type": self.title_type.value if self.title_type else None,
            "description": self.description,
            "cover_path": _cover_to_url(self.cover_path),
            "is_pinned": self.is_pinned,
            "pinned_at": self.pinned_at.isoformat() if self.pinned_at else None,
            "sort_order": self.sort_order,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class DocBookmark(Base):
    """收藏"""
    __tablename__ = "doc_bookmark"
    __table_args__ = (UniqueConstraint("user_no", "library_id", name="uq_bookmark_user_lib"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="收藏者")
    library_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="被收藏的文档库")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_no": self.user_no,
            "library_id": self.library_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class DocReview(Base):
    """审核记录"""
    __tablename__ = "doc_review"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    library_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="被审核的文档库")
    submitter_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="提交者")
    reviewer_no: Mapped[int | None] = mapped_column(Integer, comment="审核人（AI审核时为NULL）")
    review_type: Mapped[ReviewType] = mapped_column(
        Enum(ReviewType), default=ReviewType.AI, comment="审核类型"
    )
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus), default=ReviewStatus.PENDING, comment="审核状态"
    )
    reason: Mapped[str | None] = mapped_column(String(512), comment="审核意见/不通过原因")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "library_id": self.library_id,
            "submitter_no": self.submitter_no,
            "reviewer_no": self.reviewer_no,
            "review_type": self.review_type.value if self.review_type else None,
            "status": self.status.value if self.status else None,
            "reason": self.reason,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
