"""过期任务清理定时任务

每 20 秒检查一次超时任务。上传任务按真实进度判断，排队和处理任务按守护心跳判断。
"""

import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_

from app.config import settings
from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus
from app.services.task_execution import Attempt
from app.services.task_service import cleanup_oss_file
from app.services.oss_service import abort_parts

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


def _expire(task: TranscribeTask, now: datetime, startup: bool) -> bool:
    status = task.status
    if startup and status == TaskStatus.QUEUED:
        cutoff = None
    elif status == TaskStatus.UPLOADING:
        cutoff = now - timedelta(seconds=settings.storage.upload_stale_timeout_seconds)
    else:
        cutoff = now - TASK_STALE_THRESHOLD
    attempt = Attempt(task.task_id, task.attempt_no)
    reason = f"{STATUS_MSG[status]}时发生异常，任务失败，请重试"
    with SessionLocal.begin() as db:
        if not attempt.fail(db, status, reason, before=cutoff):
            return False
    # 候选快照已经脱离会话。只有赢得超时更新的轮次才能清理文件。
    logger.warning("[%s] 第 %s 轮 %s 超时", task.task_id, task.attempt_no, status.value)
    _cleanup_stale_partial_upload(task)
    if status == TaskStatus.UPLOADING and task.oss_upload_id:
        abort_parts(task.oss_key, task.oss_upload_id)
    if task.oss_key:
        cleanup_oss_file(task.task_id, task.oss_key)
    return True


def _cleanup(startup: bool):
    now = datetime.now()
    with SessionLocal() as db:
        candidates = {t.task_id: t for t in _find_stale_tasks(db, now)}
        if startup:
            # 单进程重启后，内存队列已丢失。
            for task in db.query(TranscribeTask).filter_by(status=TaskStatus.QUEUED):
                candidates[task.task_id] = task
    for task in candidates.values():
        try:
            _expire(task, now, startup)
        except Exception:
            logger.exception("[%s] 过期任务清理异常", task.task_id)


async def cleanup_stale_tasks():
    await asyncio.to_thread(_cleanup, False)


def cleanup_stale_tasks_on_startup():
    _cleanup(True)
