"""过期任务清理定时任务

每 20 秒检查一次超时任务。上传任务按真实进度判断，排队和处理任务按守护心跳判断。
"""

import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_

from app.config import settings
from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus
from app.services.task_service import cleanup_oss_file

logger = logging.getLogger(__name__)

TASK_STALE_THRESHOLD = timedelta(seconds=60)

STATUS_MSG = {
    TaskStatus.UPLOADING: "上传",
    TaskStatus.PENDING: "等待处理",
    TaskStatus.QUEUED: "排队等待",
    TaskStatus.PROCESSING: "转写",
}


def _cleanup_stale_partial_upload(task: TranscribeTask) -> None:
    """清理无心跳上传任务遗留的分片文件。"""
    if task.status != TaskStatus.UPLOADING:
        return
    created_at = task.created_at or datetime.now()
    task_dir = (
        settings.storage.upload_dir
        / str(created_at.year)
        / f"{created_at.month:02d}"
        / f"{created_at.day:02d}"
        / task.task_id
    )
    file_ext = Path(task.original_filename).suffix.lower()
    (task_dir / f"{task.task_id}{file_ext}.part").unlink(missing_ok=True)
    (task_dir / f"{task.task_id}{file_ext}").unlink(missing_ok=True)
    try:
        task_dir.rmdir()
    except OSError:
        pass


def _find_stale_tasks(db, now: datetime) -> list[TranscribeTask]:
    """按状态使用不同阈值：上传看进度，排队和后台处理看 guardian 心跳。"""
    upload_cutoff = now - timedelta(seconds=settings.storage.upload_stale_timeout_seconds)
    task_cutoff = now - TASK_STALE_THRESHOLD
    return db.query(TranscribeTask).filter(
        or_(
            and_(
                TranscribeTask.status == TaskStatus.UPLOADING,
                TranscribeTask.updated_at < upload_cutoff,
            ),
            and_(
                TranscribeTask.status.in_([
                    TaskStatus.PENDING,
                    TaskStatus.QUEUED,
                    TaskStatus.PROCESSING,
                ]),
                TranscribeTask.updated_at < task_cutoff,
            ),
        )
    ).all()


async def cleanup_stale_tasks():
    """检查超时的任务，自动标记为失败"""
    logger.debug("[过期清理] 开始检查过期任务...")
    db = SessionLocal()
    try:
        stale_tasks = _find_stale_tasks(db, datetime.now())

        if not stale_tasks:
            return

        for task in stale_tasks:
            old_status = task.status
            _cleanup_stale_partial_upload(task)
            task.error_message = f"{STATUS_MSG.get(old_status, '处理')}时发生异常，任务失败，请重试"
            task.status = TaskStatus.FAILED
            logger.warning(
                f"[{task.task_id}] 过期任务清理: {old_status.value} -> FAILED, "
                f"user_no={task.user_no}, file={task.original_filename}, "
                f"uploaded={task.upload_received_bytes}/{task.file_size}, last_update={task.updated_at}"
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
        stale_tasks = _find_stale_tasks(db, datetime.now())

        # 补充：QUEUED 状态（排队等待信号量）也一并清理
        queued_tasks = db.query(TranscribeTask).filter(
            TranscribeTask.status == TaskStatus.QUEUED,
        ).all()
        seen = {t.task_id for t in stale_tasks}
        for t in queued_tasks:
            if t.task_id not in seen:
                stale_tasks.append(t)

        if not stale_tasks:
            return

        for task in stale_tasks:
            old_status = task.status
            _cleanup_stale_partial_upload(task)
            task.error_message = f"{STATUS_MSG.get(old_status, '处理')}时发生异常，任务失败，请重试"
            task.status = TaskStatus.FAILED
            logger.warning(
                f"[{task.task_id}] 启动清理过期任务: {old_status.value} -> FAILED, "
                f"user_no={task.user_no}, file={task.original_filename}, "
                f"uploaded={task.upload_received_bytes}/{task.file_size}, last_update={task.updated_at}"
            )
            if task.oss_key:
                cleanup_oss_file(task.task_id, task.oss_key)

        db.commit()
        logger.info(f"[启动清理] 共清理 {len(stale_tasks)} 个过期任务")

    except Exception as e:
        logger.error(f"[启动清理] 清理异常: {type(e).__name__}: {e}", exc_info=True)
    finally:
        db.close()
