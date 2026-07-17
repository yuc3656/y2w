"""速率限制服务"""

import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.models.task import TranscribeTask
from app.models.user import SysUser, UserType
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)


def check_rate_limit(db: Session, user_no: int):
    """检查用户提交频率，超限抛出 BusinessException(429)"""
    cfg = settings.rate_limit

    # TOP 用户不限速
    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
    if user and user.user_type == UserType.TOP:
        return

    now = datetime.now()

    # 过去1分钟
    if cfg.per_minute > 0:
        count = db.query(TranscribeTask).filter(
            TranscribeTask.user_no == user_no,
            TranscribeTask.created_at >= now - timedelta(minutes=1),
        ).count()
        if count >= cfg.per_minute:
            raise BusinessException(
                f"操作过于频繁，每分钟最多{cfg.per_minute}次", 429,
            )

    # 过去1小时
    if cfg.per_hour > 0:
        count = db.query(TranscribeTask).filter(
            TranscribeTask.user_no == user_no,
            TranscribeTask.created_at >= now - timedelta(hours=1),
        ).count()
        if count >= cfg.per_hour:
            raise BusinessException(
                f"操作过于频繁，每小时最多{cfg.per_hour}次", 429,
            )

    # 过去24小时
    if cfg.per_day > 0:
        count = db.query(TranscribeTask).filter(
            TranscribeTask.user_no == user_no,
            TranscribeTask.created_at >= now - timedelta(days=1),
        ).count()
        if count >= cfg.per_day:
            raise BusinessException(
                f"今日任务数量已达上限（{cfg.per_day}个），请明天再试", 429,
            )
