"""转写任务失败预警定时任务

每 10 分钟检查一次最近失败的任务，排除用户限制/取消类错误后发送预警邮件。
"""

import logging
from datetime import datetime, timedelta

from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus
from app.services.diagnosis_service import EXCLUDE_KEYWORDS
from app.services.email_service import send_failure_alert

logger = logging.getLogger(__name__)

# ── 不需要预警的错误关键词（用户限制 / 用户操作类） ──
# 清单已抽到 services/diagnosis_service.py 作为单一来源：
# agent 的 diagnose_task 也用它判断"用户原因 vs 系统原因"，避免两份漂移。


def _is_excluded(error_message: str | None) -> bool:
    """判断错误信息是否属于不需要预警的类别"""
    if not error_message:
        # 无 error_message 的失败通常是用户取消，跳过
        return True
    return any(kw in error_message for kw in EXCLUDE_KEYWORDS)


def _mark_alerted(db, task):
    db.query(TranscribeTask).filter_by(
        task_id=task.task_id, attempt_no=task.attempt_no, status=TaskStatus.FAILED,
    ).update({"alerted": True, "updated_at": TranscribeTask.updated_at}, synchronize_session=False)


async def check_and_alert():
    """检查最近失败的任务并发送预警邮件"""
    db = SessionLocal()
    try:
        # 查询最近 1 小时内失败且未预警的任务
        cutoff = datetime.now() - timedelta(hours=1)
        failed_tasks = db.query(TranscribeTask).filter(
            TranscribeTask.status == TaskStatus.FAILED,
            TranscribeTask.alerted == False,
            TranscribeTask.updated_at >= cutoff,
        ).all()

        if not failed_tasks:
            logger.debug("[失败预警] 无新失败任务")
            return

        logger.info(f"[失败预警] 发现 {len(failed_tasks)} 个未预警的失败任务，开始过滤")

        # 过滤掉用户限制/取消类错误
        to_alert = []
        skipped = 0
        for task in failed_tasks:
            if _is_excluded(task.error_message):
                # 标记为已预警（虽然是跳过的，避免下次重复检查）
                _mark_alerted(db, task)
                skipped += 1
                continue
            to_alert.append(task)

        if skipped > 0:
            logger.info(f"[失败预警] 跳过 {skipped} 个用户原因失败（限制/取消）")

        if not to_alert:
            db.commit()
            logger.info("[失败预警] 所有失败任务均为用户原因，无需预警")
            return

        # 构建邮件内容
        task_dicts = []
        for task in to_alert:
            task_dicts.append({
                "task_id": task.task_id,
                "original_filename": task.original_filename,
                "created_at": task.created_at,
                "asr_model": task.asr_model,
                "error_message": task.error_message,
                "user_no": task.user_no,
            })

        # 保留候选的原轮次，发送邮件期间不持有已跳过任务的行锁或连接。
        for task in to_alert:
            db.expunge(task)
        db.commit()
        logger.info(f"[失败预警] 正在发送预警邮件，包含 {len(to_alert)} 个任务...")
        send_failure_alert(task_dicts)

        # 标记为已预警
        for task in to_alert:
            _mark_alerted(db, task)
        db.commit()

        logger.info(f"[失败预警] 预警邮件已发送，任务ID: {[t.task_id for t in to_alert]}")

    except Exception as e:
        logger.error(f"[失败预警] 检查异常: {type(e).__name__}: {e}", exc_info=True)
        db.rollback()
    finally:
        db.close()
