"""转写任务笔记数据模型。"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class TaskNote(Base):
    """每个转写任务最多一篇 Markdown 笔记。"""

    __tablename__ = "task_note"
    __table_args__ = (UniqueConstraint("task_id", name="uq_task_note_task_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联转写任务ID")
    content: Mapped[str] = mapped_column(MEDIUMTEXT, nullable=False, comment="Markdown原文")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="乐观锁版本")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self) -> dict:
        return {
            "exists": True,
            "content": self.content,
            "version": self.version,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
