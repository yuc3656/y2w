"""转写任务的统一读写权限检查。"""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.document import DocItem, DocLibrary, ReviewStatus
from app.models.task import TranscribeTask
from app.models.user import SysUser, UserType


def _has_public_library_access(db: Session, task_id: str, lib_id: int | None = None) -> bool:
    query = (
        db.query(DocItem.id)
        .join(DocLibrary, DocLibrary.id == DocItem.library_id)
        .filter(
            DocItem.task_id == task_id,
            DocLibrary.is_public.is_(True),
            DocLibrary.review_status == ReviewStatus.APPROVED,
            DocLibrary.is_deleted.is_(False),
        )
    )
    if lib_id is not None:
        query = query.filter(DocItem.library_id == lib_id)
    return query.first() is not None


def check_task_read_access(
    task: TranscribeTask,
    user: SysUser | None,
    db: Session,
    lib_id: int | None = None,
) -> None:
    """允许所有者、管理员或任务所在公开库的访客读取。"""
    if user and (task.user_no == user.user_no or user.user_type in (UserType.ADMIN, UserType.TOP)):
        return
    if _has_public_library_access(db, task.task_id, lib_id):
        return
    if user is None:
        raise HTTPException(status_code=401, detail="请登录后访问该任务")
    raise HTTPException(status_code=403, detail="无权访问该任务")


def check_task_owner(task: TranscribeTask, user: SysUser) -> None:
    """笔记等归属数据仅允许任务所有者修改，管理员不自动越权。"""
    if task.user_no != user.user_no:
        raise HTTPException(status_code=403, detail="只有任务所有者可以修改笔记")
