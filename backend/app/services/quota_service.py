"""用户月度配额服务"""

import math
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models.quota import TaskQuota, UserQuota
from app.models.task import TranscribeTask
from app.models.user import SysUser, UserType
from app.exceptions import BusinessException


# ASR 模型额度倍率
ASR_QUOTA_MULTIPLIERS = {
    "doubao_v2": 1.0,      # 豆包 ASR 基准
    "sensevoice": 0.1,     # y2w ASR 本地部署，几乎免费
}


def get_quota_multiplier(asr_model: str) -> float:
    """获取 ASR 模型的额度倍率"""
    return ASR_QUOTA_MULTIPLIERS.get(asr_model, 1.0)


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


def billable_seconds(duration: float, model: str) -> int:
    if not math.isfinite(duration) or duration <= 0:
        raise BusinessException("无法读取有效音频时长，请检查文件")
    return max(1, math.ceil(duration * get_quota_multiplier(model)))


def _lock_quota(db: Session, user_no: int) -> tuple[SysUser, UserQuota]:
    """先锁用户再锁月配额，包含首次建行和月初重置。事务由调用者提交。"""
    user = db.query(SysUser).filter_by(user_no=user_no).populate_existing().with_for_update().one()
    quota = db.query(UserQuota).filter_by(user_no=user_no).populate_existing().with_for_update().one_or_none()
    now = datetime.now()
    if quota is None:
        quota = UserQuota(user_no=user_no, period_year=now.year, period_month=now.month, used_seconds=0)
        db.add(quota)
    elif (quota.period_year, quota.period_month) != (now.year, now.month):
        quota.period_year, quota.period_month = now.year, now.month
        quota.used_seconds = 0
        quota.limit_manually_set = False
    _sync_quota_limit(quota, user)
    db.flush()
    return user, quota


def _period(quota: UserQuota) -> int:
    return quota.period_year * 100 + quota.period_month


def reserved_seconds(db: Session, quota: UserQuota, *, lock: bool = False) -> int:
    query = db.query(func.sum(TaskQuota.seconds)).filter(
        TaskQuota.user_no == quota.user_no,
        TaskQuota.period == _period(quota),
        TaskQuota.state == "reserved",
    )
    # 管理端的请求可能已建立了旧读快照，编辑限额前需要当前读。
    if lock:
        query = query.with_for_update()
    return int(query.scalar() or 0)


def reserve_quota(db: Session, task: TranscribeTask, duration: float) -> None:
    """在独立短事务中调用。锁定本轮任务后，只做当前读，拿到用户锁后再建立读快照。"""
    seconds = billable_seconds(duration, task.asr_model or "doubao_v2")
    if task.user_no is None:
        return
    user, quota = _lock_quota(db, task.user_no)
    guest = user.user_type == UserType.GUEST
    needs_phone = user.user_type != UserType.TOP and not (user.phone and user.phone_verified)
    limits = settings.guest_limits
    if (limits.enabled and task.asr_model != "sensevoice" and (guest or needs_phone)
            and duration > limits.max_duration_seconds):
        action = "请注册正式账号解锁更长时长" if guest else "请认证手机号解锁正式权益"
        raise BusinessException(
            f"当前时长{duration / 60:.1f}分钟，豆包ASR单次最大可处理"
            f"{limits.max_duration_seconds // 60}分钟，{action}，或使用 y2w ASR（不限时长）"
        )

    existing = db.get(TaskQuota, (task.task_id, task.attempt_no))
    if existing:
        if existing.state == "reserved" and existing.seconds == (0 if quota.unlimited else seconds):
            return
        raise RuntimeError("本轮任务已有不同的配额记录")
    if quota.unlimited:
        seconds = 0
    elif quota.used_seconds + reserved_seconds(db, quota) + seconds > quota.monthly_limit_seconds:
        hint = (f"游客每月仅可转写{settings.user_quota.guest_monthly_limit_seconds // 3600}小时"
                if guest else "本月剩余额度不足")
        raise BusinessException(f"当前时长{duration / 60:.1f}分钟超限，{hint}", 403)
    db.add(TaskQuota(task_id=task.task_id, attempt_no=task.attempt_no, user_no=user.user_no,
                     period=_period(quota), seconds=seconds, state="reserved"))


def settle_quota(db: Session, task: TranscribeTask) -> None:
    """与 PROCESSING → COMPLETED 同事务。月度汇总已翻月时只结算原月流水。"""
    if task.user_no is None:
        return
    quota = db.query(UserQuota).filter_by(user_no=task.user_no).with_for_update().one()
    entry = db.query(TaskQuota).filter_by(
        task_id=task.task_id, attempt_no=task.attempt_no, user_no=task.user_no, state="reserved"
    ).with_for_update().one()
    if entry.period == _period(quota):
        quota.used_seconds += entry.seconds
    entry.state = "settled"


def release_quota(db: Session, task_id: str, attempt_no: int) -> None:
    db.query(TaskQuota).filter_by(task_id=task_id, attempt_no=attempt_no, state="reserved").update(
        {"state": "released"}, synchronize_session=False,
    )


def get_quota_info(db: Session, user_no: int) -> dict:
    """已使用只包含已结算秒数。可用额度同时扣除本月在途任务。"""
    _, quota = _lock_quota(db, user_no)
    db.commit()
    db.refresh(quota)
    if quota.unlimited:
        return {"unlimited": True, "total_seconds": 0, "used_seconds": 0,
                "reserved_seconds": 0, "remaining_seconds": -1}
    reserved = reserved_seconds(db, quota)
    return {
        "unlimited": False,
        "total_seconds": quota.monthly_limit_seconds,
        "used_seconds": quota.used_seconds,
        "reserved_seconds": reserved,
        "remaining_seconds": max(0, quota.monthly_limit_seconds - quota.used_seconds - reserved),
    }


def check_and_raise_if_quota_exceeded(db: Session, user_no: int, asr_model: str = "doubao_v2"):
    """创建时仅粗查。ASR 前在锁内按真实时长判断。"""
    info = get_quota_info(db, user_no)
    if not info["unlimited"] and info["remaining_seconds"] <= 0:
        if info["reserved_seconds"]:
            raise BusinessException("本月可用额度已被进行中的任务占用，请等待任务结束", 403)
        raise BusinessException(
            f"本月免费时长已用完（{info['total_seconds'] // 3600}小时），下月1日自动刷新", 403
        )
