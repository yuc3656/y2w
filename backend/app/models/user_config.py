"""用户配置表 —— 通用 key-value 存储，替代 sys_user 上的单列偏好"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class UserConfig(Base):
    """用户配置表：每个用户可存储多个 key-value 配置项"""
    __tablename__ = "user_config"
    __table_args__ = (
        UniqueConstraint("user_no", "config_key", name="uq_user_config_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="客户编号")
    config_key: Mapped[str] = mapped_column(String(64), nullable=False, comment="配置键")
    config_value: Mapped[str | None] = mapped_column(String(512), comment="配置值")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
