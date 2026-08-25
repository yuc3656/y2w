"""用户文档阅读历史模型。"""

from datetime import datetime

from sqlalchemy import BigInteger, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class ReadingHistory(Base):
    """每个用户对同一任务只保留一条最近阅读记录。"""

    __tablename__ = "reading_history"
    __table_args__ = (
        UniqueConstraint("user_no", "task_id", name="uq_reading_history_user_task"),
        Index("idx_reading_history_user_last_read", "user_no", "last_read_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="阅读用户")
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联转写任务ID")
    library_id: Mapped[int | None] = mapped_column(BigInteger, comment="最近阅读所在文档库")
    item_id: Mapped[int | None] = mapped_column(BigInteger, comment="最近阅读的文档条目")
    reader_sort: Mapped[str | None] = mapped_column(String(16), comment="连续阅读目录排序")
    title_snapshot: Mapped[str] = mapped_column(String(256), nullable=False, comment="标题快照")
    description_snapshot: Mapped[str | None] = mapped_column(String(512), comment="描述快照")
    library_title_snapshot: Mapped[str | None] = mapped_column(String(128), comment="文档库标题快照")
    read_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="累计阅读次数")
    first_read_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, server_default=func.now(), comment="首次阅读时间"
    )
    last_read_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, server_default=func.now(), comment="最近阅读时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), nullable=False, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
