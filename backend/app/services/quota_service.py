"""用户月度配额服务"""

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import settings
from app.models.quota import UserQuota
from app.models.user import SysUser, UserType
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)


def _sync_quota_limit(quota: UserQuota, user: SysUser | None):
    """根据当前用户类型同步配额上限，处理用户类型升级场景。
    如果配额由管理员手动设置(limit_manually_set=True)，则跳过 monthly_limit_seconds 同步。"""
    if user and user.user_type == UserType.TOP:
        quota.unlimited = True
        quota.monthly_limit_seconds = 0
    elif user and user.user_type == UserType.GUEST:
        quota.unlimited = False
        if not quota.limit_manually_set and quota.monthly_limit_seconds != settings.user_quota.guest_monthly_limit_seconds:
            quota.monthly_limit_seconds = settings.user_quota.guest_monthly_limit_seconds
    else:
        quota.unlimited = False
        if not quota.limit_manually_set and quota.monthly_limit_seconds != settings.user_quota.default_monthly_limit_seconds:
            quota.monthly_limit_seconds = settings.user_quota.default_monthly_limit_seconds


def get_or_create_quota(db: Session, user_no: int) -> UserQuota:
    """获取当月配额记录，不存在则创建（自动重置旧周期）"""
    now = datetime.now()
    year, month = now.year, now.month

    quota = db.query(UserQuota).filter(UserQuota.user_no == user_no).first()

    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()

    if quota and quota.period_year == year and quota.period_month == month:
        # 同周期内用户类型可能已升级（如游客绑定手机号），同步更新限额
        _sync_quota_limit(quota, user)
        db.commit()
        return quota

    if quota:
        # 进入新周期，重置
        quota.period_year = year
        quota.period_month = month
        quota.used_seconds = 0
        quota.limit_manually_set = False
    else:
        quota = UserQuota(
            user_no=user_no, period_year=year, period_month=month,
            used_seconds=0,
        )
        db.add(quota)

    _sync_quota_limit(quota, user)

    db.commit()
    db.refresh(quota)
    return quota


def check_quota(db: Session, user_no: int, duration_seconds: float) -> bool:
    """检查是否有足够额度，不足返回 False"""
    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
    if user and user.user_type == UserType.TOP:
        return True

    quota = get_or_create_quota(db, user_no)
    if quota.unlimited:
        return True
    return (quota.used_seconds + int(duration_seconds)) <= quota.monthly_limit_seconds


def consume_quota(db: Session, user_no: int, duration_seconds: float):
    """任务完成后扣减额度"""
    if duration_seconds <= 0:
        return
    quota = get_or_create_quota(db, user_no)
    if quota.unlimited:
        return
    quota.used_seconds += int(duration_seconds)
    db.commit()


def get_quota_info(db: Session, user_no: int) -> dict:
    """返回前端展示的配额信息"""
    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
    if user and user.user_type == UserType.TOP:
        return {"unlimited": True, "total_seconds": 0, "used_seconds": 0, "remaining_seconds": -1}

    quota = get_or_create_quota(db, user_no)
    if quota.unlimited:
        return {"unlimited": True, "total_seconds": 0, "used_seconds": 0, "remaining_seconds": -1}

    return {
        "unlimited": False,
        "total_seconds": quota.monthly_limit_seconds,
        "used_seconds": quota.used_seconds,
        "remaining_seconds": max(0, quota.monthly_limit_seconds - quota.used_seconds),
    }


def check_and_raise_if_quota_exceeded(db: Session, user_no: int):
    """任务创建时粗略检查：剩余额度<=0 则拒绝"""
    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
    if user and user.user_type == UserType.TOP:
        return
    quota = get_or_create_quota(db, user_no)
    if quota.unlimited:
        return
    remaining = quota.monthly_limit_seconds - quota.used_seconds
    if remaining <= 0:
        raise BusinessException(
            f"本月免费时长已用完（{quota.monthly_limit_seconds // 3600}小时），"
            f"下月1日自动刷新",
            403,
        )


def check_user_quota_for_duration(db: Session, user_no: int, duration_seconds: float):
    """进入 ASR 前精确检查：当前时长是否超限"""
    if not check_quota(db, user_no, duration_seconds):
        user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
        if user and user.user_type == UserType.GUEST:
            raise BusinessException(
                f"当前时长{duration_seconds / 60:.1f}分钟超限，"
                f"游客每月仅可转写{settings.user_quota.guest_monthly_limit_seconds // 3600}小时，"
                f"请注册正式账号后继续使用",
                403,
            )
        raise BusinessException(
            f"当前时长{duration_seconds / 60:.1f}分钟超限，"
            f"本月剩余额度不足，请下月再试或联系管理员重置",
            403,
        )
