"""用户与认证数据模型"""

import enum
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Enum, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class UserType(str, enum.Enum):
    GUEST = "guest"
    USER = "user"
    ADMIN = "admin"
    TOP = "top"


class UserStatus(str, enum.Enum):
    ACTIVE = "active"
    DISABLED = "disabled"


class SysUser(Base):
    """客户信息表"""
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, comment="客户编号，从10001递增")
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="登录账号")
    display_name: Mapped[str | None] = mapped_column(String(64), comment="用户姓名")
    password_hash: Mapped[str | None] = mapped_column(String(256), comment="密码哈希(bcrypt)")
    user_type: Mapped[UserType] = mapped_column(
        Enum(UserType), default=UserType.GUEST, comment="用户类型"
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus), default=UserStatus.ACTIVE, comment="用户状态"
    )
    phone: Mapped[str | None] = mapped_column(String(20), default=None, comment="手机号")
    phone_verified: Mapped[bool] = mapped_column(default=False, comment="手机号是否已验证")
    default_asr_model: Mapped[str | None] = mapped_column(String(64), default=None, comment="默认ASR模型")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, comment="最后登录时间")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self, mask_phone: bool = True) -> dict:
        result = {
            "id": self.id,
            "user_no": self.user_no,
            "username": self.username,
            "display_name": self.display_name,
            "user_type": self.user_type.value if self.user_type else None,
            "status": self.status.value if self.status else None,
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if self.phone and self.phone_verified:
            if mask_phone:
                p = self.phone
                result["phone"] = p[:3] + "****" + p[-4:] if len(p) >= 7 else "***"
            else:
                result["phone"] = self.phone
        else:
            result["phone"] = None
        result["phone_verified"] = bool(self.phone_verified)
        result["default_asr_model"] = self.default_asr_model
        return result


class SysUserSession(Base):
    """客户登录状态表"""
    __tablename__ = "sys_user_session"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="客户编号")
    token: Mapped[str] = mapped_column(String(128), nullable=False, comment="登录Token")
    ip: Mapped[str | None] = mapped_column(String(45), comment="访问IP")
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="最后活跃时间"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )

