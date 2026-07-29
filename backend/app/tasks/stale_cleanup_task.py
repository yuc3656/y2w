"""过期任务清理定时任务

每 20 秒检查一次超时任务（60秒无心跳），自动标记为失败。
"""

import logging
from datetime import datetime, timedelta

from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus
from app.services.task_service import cleanup_oss_file

logger = logging.getLogger(__name__)

STALE_THRESHOLD = timedelta(seconds=60)  # 60秒未收到心跳视为超时

STATUS_MSG = {
    TaskStatus.UPLOADING: "上传",
    TaskStatus.PENDING: "等待处理",
    TaskStatus.PROCESSING: "转写",
}


async def cleanup_stale_tasks():
    """检查超时的任务，自动标记为失败"""
    logger.debug("[过期清理] 开始检查过期任务...")
    db = SessionLocal()
    try:
        cutoff = datetime.now() - STALE_THRESHOLD
        stale_tasks = db.query(TranscribeTask).filter(
            TranscribeTask.status.in_([TaskStatus.UPLOADING, TaskStatus.PENDING, TaskStatus.PROCESSING]),
            TranscribeTask.updated_at < cutoff,
        ).all()

        if not stale_tasks:
            return

        for task in stale_tasks:
            old_status = task.status
            task.error_message = f"{STATUS_MSG.get(old_status, '处理')}时发生异常，任务失败，请重试"
            task.status = TaskStatus.FAILED
            logger.warning(
                f"[{task.task_id}] 过期任务清理: {old_status.value} -> FAILED, "
                f"user_no={task.user_no}, file={task.original_filename}, last_update={task.updated_at}"
            )
            if task.oss_key:
                cleanup_oss_file(task.task_id, task.oss_key)

        db.commit()
        logger.info(f"[过期清理] 共清理 {len(stale_tasks)} 个过期任务")

    except Exception as e:
        logger.error(f"[过期清理] 清理异常: {type(e).__name__}: {e}", exc_info=True)
        db.rollback()
    finally:
        db.close()


def cleanup_stale_tasks_on_startup():
    """启动时清理卡住的任务（服务异常停机遗留）"""
    db = SessionLocal()
    try:
        cutoff = datetime.now() - STALE_THRESHOLD
        stale_tasks = db.query(TranscribeTask).filter(
            TranscribeTask.status.in_([TaskStatus.UPLOADING, TaskStatus.PENDING, TaskStatus.PROCESSING]),
            TranscribeTask.updated_at < cutoff,
        ).all()

        if not stale_tasks:
            return

        for task in stale_tasks:
            old_status = task.status
            task.error_message = f"{STATUS_MSG.get(old_status, '处理')}时发生异常，任务失败，请重试"
            task.status = TaskStatus.FAILED
            logger.warning(
                f"[{task.task_id}] 启动清理过期任务: {old_status.value} -> FAILED, "
                f"user_no={task.user_no}, file={task.original_filename}, last_update={task.updated_at}"
            )
            if task.oss_key:
                cleanup_oss_file(task.task_id, task.oss_key)

        db.commit()
        logger.info(f"[启动清理] 共清理 {len(stale_tasks)} 个过期任务")

    except Exception as e:
        logger.error(f"[启动清理] 清理异常: {type(e).__name__}: {e}", exc_info=True)
    finally:
        db.close()
