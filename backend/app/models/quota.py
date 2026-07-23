"""用户配额模型"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class UserQuota(Base):
    """用户月度ASR配额表"""
    __tablename__ = "user_quota"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, comment="用户编号")
    monthly_limit_seconds: Mapped[int] = mapped_column(
        Integer, default=18000, nullable=False, comment="月配额上限(秒), 默认5小时=18000"
    )
    used_seconds: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="当月已用(秒)"
    )
    period_year: Mapped[int] = mapped_column(Integer, nullable=False, comment="配额周期-年")
    period_month: Mapped[int] = mapped_column(Integer, nullable=False, comment="配额周期-月")
    unlimited: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否无限制(仅TOP)"
    )
    limit_manually_set: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否管理员手动设置限额"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
