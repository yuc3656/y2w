"""用户反馈会话数据模型。"""

import enum
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class FeedbackCategory(str, enum.Enum):
    TASK_FAILURE = "task_failure"
    BUG = "bug"
    SUGGESTION = "suggestion"
    QUESTION = "question"
    OTHER = "other"


class FeedbackStatus(str, enum.Enum):
    WAITING_ADMIN = "WAITING_ADMIN"
    WAITING_USER = "WAITING_USER"
    RESOLVED = "RESOLVED"


class FeedbackSenderType(str, enum.Enum):
    USER = "USER"
    ADMIN = "ADMIN"


class UserFeedback(Base):
    __tablename__ = "user_feedback"
    __table_args__ = (
        Index("ix_feedback_user_time", "user_no", "last_message_at"),
        Index("ix_feedback_status_time", "status", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    feedback_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, comment="反馈业务编号")
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="反馈创建人编号")
    category: Mapped[str] = mapped_column(String(32), nullable=False, comment="反馈分类")
    title: Mapped[str] = mapped_column(String(100), nullable=False, comment="反馈标题")
    related_task_id: Mapped[str | None] = mapped_column(String(64), comment="关联任务ID")
    task_snapshot: Mapped[dict | None] = mapped_column(JSON, comment="提交时的安全任务快照")
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=FeedbackStatus.WAITING_ADMIN.value, comment="反馈状态"
    )
    last_sender_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=FeedbackSenderType.USER.value, comment="最后发送方"
    )
    last_message_id: Mapped[int | None] = mapped_column(BigInteger, comment="最后消息ID")
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="最后消息时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )


class FeedbackMessage(Base):
    __tablename__ = "feedback_message"
    __table_args__ = (Index("ix_feedback_message", "feedback_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    feedback_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="反馈主题ID")
    sender_user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="发送者编号")
    sender_type: Mapped[str] = mapped_column(String(16), nullable=False, comment="发送者类型")
    content: Mapped[str] = mapped_column(MEDIUMTEXT, nullable=False, comment="纯文本消息")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )


class FeedbackAttachment(Base):
    __tablename__ = "feedback_attachment"
    __table_args__ = (Index("ix_feedback_attachment_message", "message_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="关联消息ID")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="服务端存储路径")
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False, comment="识别后的MIME类型")
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="文件大小")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )


class FeedbackReadState(Base):
    __tablename__ = "feedback_read_state"
    __table_args__ = (
        UniqueConstraint("feedback_id", "user_no", name="uq_feedback_reader"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    feedback_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="反馈主题ID")
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="阅读者编号")
    last_read_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, comment="最后已读消息ID")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
