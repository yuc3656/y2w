"""任务写入边界。每次后台操作独占短会话，不在网络或文件操作期间持锁。"""

import asyncio
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.task import TaskStatus, TranscribeTask
from app.services.quota_service import release_quota, reserve_quota, settle_quota
from app.services.search_jobs import enqueue_search


class AttemptStopped(Exception):
    """本轮被取消、替换、清理或删除。"""


@dataclass(frozen=True)
class Attempt:
    task_id: str
    number: int

    def rows(self, db: Session, status: TaskStatus):
        return db.query(TranscribeTask).filter_by(
            task_id=self.task_id, attempt_no=self.number, status=status,
        )

    def update(self, db: Session, expected: TaskStatus, **values) -> bool:
        return self.rows(db, expected).update(
            {**values, "updated_at": datetime.now()}, synchronize_session=False,
        ) == 1

    def queue(self) -> bool:
        with SessionLocal.begin() as db:
            return self.update(db, TaskStatus.PENDING, status=TaskStatus.QUEUED)

    def start(self) -> TranscribeTask | None:
        with SessionLocal.begin() as db:
            if not self.update(db, TaskStatus.QUEUED, status=TaskStatus.PROCESSING):
                return None
            task = self.rows(db, TaskStatus.PROCESSING).one()
            db.expunge(task)
            return task

    def touch(self, status: TaskStatus) -> bool:
        with SessionLocal.begin() as db:
            return self.update(db, status)

    def _write(self, values: dict) -> None:
        with SessionLocal.begin() as db:
            if not self.update(db, TaskStatus.PROCESSING, **values):
                raise AttemptStopped

    async def checkpoint(self, **values) -> None:
        """开始下一项高成本操作前复核本轮，必要时同时发布中间结果。"""
        await asyncio.to_thread(self._write, values)

    def reserve(self, duration: float) -> None:
        with SessionLocal.begin() as db:
            # 本事务在用户锁之前不能做普通 SELECT，防止 MySQL RR 看到旧的预占快照。
            task = self.rows(db, TaskStatus.PROCESSING).with_for_update().one_or_none()
            if task is None:
                raise AttemptStopped
            reserve_quota(db, task, duration)
            task.duration = duration
            task.updated_at = datetime.now()

    def complete(self, audio_path: str, result_path: str) -> None:
        with SessionLocal.begin() as db:
            if not self.update(db, TaskStatus.PROCESSING, status=TaskStatus.COMPLETED,
                               audio_path=audio_path, result_path=result_path):
                raise AttemptStopped
            settle_quota(db, self.rows(db, TaskStatus.COMPLETED).one())
            enqueue_search(db, "task", self.task_id)

    def fail(self, db: Session, status: TaskStatus, message: str, *, before: datetime | None = None) -> bool:
        """调用者提交。超时判断和状态变更在同一条 SQL 中完成。"""
        if status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
            return False
        query = self.rows(db, status)
        if before is not None:
            query = query.filter(TranscribeTask.updated_at < before)
        changed = query.update(
            {"status": TaskStatus.FAILED, "error_message": message, "updated_at": datetime.now()},
            synchronize_session=False,
        )
        if changed and status == TaskStatus.PROCESSING:
            release_quota(db, self.task_id, self.number)
        return changed == 1

    def abort(self, status: TaskStatus, message: str) -> bool:
        with SessionLocal.begin() as db:
            return self.fail(db, status, message)
