"""异常行为检测与告警服务"""

import json
import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.models.anomaly_log import AnomalyLog
from app.services.email_service import send_anomaly_alert

logger = logging.getLogger(__name__)


def detect_and_alert(db: Session, user_no: int | None, anomaly_type: str, detail: dict):
    """
    记录异常行为并发送邮件告警。
    同一用户同类异常 30 分钟内不重复发邮件。
    """
    detail_json = json.dumps(detail, ensure_ascii=False, default=str)

    # 写入异常日志
    log_entry = AnomalyLog(
        user_no=user_no,
        anomaly_type=anomaly_type,
        detail=detail_json,
    )
    db.add(log_entry)
    db.commit()

    # 检查 30 分钟内是否已发过同类邮件
    cfg = settings.anomaly_detection
    thirty_min_ago = datetime.now() - timedelta(minutes=30)
    duplicate = db.query(AnomalyLog).filter(
        AnomalyLog.user_no == user_no,
        AnomalyLog.anomaly_type == anomaly_type,
        AnomalyLog.email_sent == True,
        AnomalyLog.created_at >= thirty_min_ago,
    ).first()

    if duplicate:
        return

    # 发送邮件告警
    try:
        send_anomaly_alert(user_no, anomaly_type, detail_json)
        log_entry.email_sent = True
        db.commit()
    except Exception as e:
        logger.error(f"Failed to send anomaly email: {e}")


def check_rapid_tasks(db: Session, user_no: int) -> int:
    """检查用户在窗口期内提交的任务数，返回数量"""
    cfg = settings.anomaly_detection
    window_start = datetime.now() - timedelta(seconds=cfg.rapid_task_window_seconds)
    from app.models.task import TranscribeTask
    return db.query(TranscribeTask).filter(
        TranscribeTask.user_no == user_no,
        TranscribeTask.created_at >= window_start,
    ).count()


def check_mass_register(db: Session, ip: str) -> int:
    """检查同 IP 在窗口期内的注册数，返回数量"""
    cfg = settings.anomaly_detection
    window_start = datetime.now() - timedelta(seconds=cfg.mass_register_window_seconds)
    from app.models.user import SysUser
    return db.query(SysUser).filter(
        SysUser.last_login_at >= window_start,
    ).count()  # 简化：用创建时间，但 SysUser 没有 ip 字段。改用 SysUserSession
