"""单进程增量索引队列。仅存业务主键，不复制正文。"""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class SearchJob(Base):
    __tablename__ = "search_job"
    __table_args__ = (Index("ix_search_job_ready", "ready_at", "created_at"),)

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    target: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[str] = mapped_column(String(32))
    failures: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    ready_at: Mapped[datetime] = mapped_column(DateTime)
