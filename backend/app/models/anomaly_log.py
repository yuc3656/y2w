"""异常行为日志模型"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class AnomalyLog(Base):
    """异常行为日志表"""
    __tablename__ = "anomaly_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int | None] = mapped_column(Integer, comment="关联用户编号")
    ip: Mapped[str | None] = mapped_column(String(45), comment="关联IP")
    anomaly_type: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="异常类型: rate_abuse/quota_exceed/mass_register/rapid_task"
    )
    detail: Mapped[str | None] = mapped_column(Text, comment="异常详情JSON")
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已发送邮件告警")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
