"""短信验证码模型"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class SmsCode(Base):
    """短信验证码记录表"""
    __tablename__ = "sms_code"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False, comment="手机号")
    code: Mapped[str] = mapped_column(String(10), nullable=False, comment="验证码")
    ip: Mapped[str] = mapped_column(String(45), nullable=False, comment="发送时的客户端IP")
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="过期时间")
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否已使用")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
