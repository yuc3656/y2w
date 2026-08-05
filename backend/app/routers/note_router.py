"""转写任务 Markdown 笔记 API（多笔记版本）。"""

import logging
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.task import TaskStatus, TranscribeTask
from app.models.user import SysUser, UserType
from app.routers.auth_router import get_current_user_dep, get_optional_user_dep
from app.services.note_service import (
    NoteLimitExceededError,
    NoteNotFoundError,
    NoteVersionConflictError,
    create_note,
    delete_note,
    get_note_by_id,
    get_notes,
    save_note_sort_order,
    update_note,
)
from app.services.task_access_service import check_task_owner, check_task_read_access

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tasks", tags=["任务笔记"])


class NoteCreateRequest(BaseModel):
    content: str


class NoteUpdateRequest(BaseModel):
    content: str
    version: int = Field(ge=1)


class NoteSortRequest(BaseModel):
    note_ids: list[str]


def _get_completed_task(db: Session, task_id: str) -> TranscribeTask:
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="只有已完成任务可以使用笔记")
    return task


def _check_can_edit(task: TranscribeTask, user: SysUser | None) -> bool:
    """检查用户是否有编辑权限（任务所有者或管理员）"""
    if not user:
        return False
    if task.user_no == user.user_no:
        return True
    return user.user_type in (UserType.ADMIN, UserType.TOP)


def _raise_content_error(exc: Exception) -> None:
    if isinstance(exc, OverflowError):
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    raise HTTPException(status_code=422, detail=str(exc)) from exc


def _raise_version_conflict() -> None:
    raise HTTPException(
        status_code=409,
        detail={"code": "NOTE_VERSION_CONFLICT", "message": "笔记已在其他页面更新，请加载最新内容"},
    )


@router.get("/{task_id}/note", summary="获取任务笔记列表")
async def get_task_notes(
    task_id: str,
    lib_id: int | None = Query(None, description="从公开文档库访问时传入"),
    user: SysUser | None = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_read_access(task, user, db, lib_id)

    can_edit = _check_can_edit(task, user)
    user_no = user.user_no if user else None
    notes = get_notes(db, task_id, user_no)

    return {
        "notes": [
            {**n.to_dict(), "can_edit": can_edit}
            for n in notes
        ],
        "max_notes": settings.task.max_notes_per_task,
        "can_create": can_edit,
    }


@router.post("/{task_id}/note", status_code=201, summary="新建任务笔记")
async def create_task_note(
    task_id: str,
    payload: NoteCreateRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_owner(task, user)
    try:
        note = create_note(db, task_id, payload.content, task_user_no=task.user_no)
    except NoteLimitExceededError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValueError, OverflowError) as exc:
        _raise_content_error(exc)
    logger.info("创建任务笔记: task_id=%s, note_id=%s, version=%s, bytes=%s",
                task_id, note.id, note.version, len(payload.content.encode("utf-8")))
    return {**note.to_dict(), "can_edit": True}


@router.put("/{task_id}/note/{note_id}", summary="编辑任务笔记")
async def update_task_note(
    task_id: str,
    note_id: int,
    payload: NoteUpdateRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_owner(task, user)

    # 验证笔记属于该任务
    note = get_note_by_id(db, note_id)
    if not note or note.task_id != task_id:
        raise HTTPException(status_code=404, detail="笔记不存在")

    try:
        updated = update_note(db, note_id, payload.content, payload.version)
    except NoteVersionConflictError:
        logger.warning("任务笔记版本冲突: task_id=%s, note_id=%s, submitted_version=%s", task_id, note_id, payload.version)
        _raise_version_conflict()
    except (ValueError, OverflowError) as exc:
        _raise_content_error(exc)
    if not updated:
        raise HTTPException(status_code=404, detail="笔记不存在")
    logger.info("编辑任务笔记: task_id=%s, note_id=%s, version=%s, bytes=%s",
                task_id, note_id, updated.version, len(payload.content.encode("utf-8")))
    return {**updated.to_dict(), "can_edit": True}


@router.delete("/{task_id}/note/{note_id}", status_code=204, summary="删除任务笔记")
async def delete_task_note(
    task_id: str,
    note_id: int,
    version: int = Query(..., ge=1),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_owner(task, user)

    # 验证笔记属于该任务
    note = get_note_by_id(db, note_id)
    if not note or note.task_id != task_id:
        raise HTTPException(status_code=404, detail="笔记不存在")

    try:
        deleted = delete_note(db, note_id, version)
    except NoteVersionConflictError:
        logger.warning("删除任务笔记版本冲突: task_id=%s, note_id=%s, submitted_version=%s", task_id, note_id, version)
        _raise_version_conflict()
    if not deleted:
        raise HTTPException(status_code=404, detail="笔记不存在")
    logger.info("删除任务笔记: task_id=%s, note_id=%s, version=%s", task_id, note_id, version)
    return Response(status_code=204)


@router.put("/{task_id}/note-sort-order", summary="保存笔记排序")
async def update_note_sort_order(
    task_id: str,
    payload: NoteSortRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    # 所有登录用户都可以保存自己的排序（不限于所有者）
    if not user:
        raise HTTPException(status_code=401, detail="请登录后操作")

    try:
        save_note_sort_order(
            db=db,
            user_no=user.user_no,
            task_id=task_id,
            task_user_no=task.user_no,
            note_ids=payload.note_ids,
        )
    except Exception as exc:
        logger.error("保存笔记排序失败: task_id=%s, user_no=%s, error=%s", task_id, user.user_no, exc)
        raise HTTPException(status_code=500, detail="保存排序失败") from exc

    logger.info("保存笔记排序: task_id=%s, user_no=%s, count=%s", task_id, user.user_no, len(payload.note_ids))
    return {"ok": True}


@router.get("/{task_id}/note/{note_id}/download", summary="下载单篇笔记")
async def download_task_note(
    task_id: str,
    note_id: int,
    lib_id: int | None = Query(None, description="从公开文档库访问时传入"),
    user: SysUser | None = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_read_access(task, user, db, lib_id)

    note = get_note_by_id(db, note_id)
    if not note or note.task_id != task_id:
        raise HTTPException(status_code=404, detail="笔记不存在")

    raw_title = task.smart_title or task.original_filename.rsplit(".", 1)[0] or "任务"
    safe_title = re.sub(r'[<>:"/\\|?*\r\n]+', "_", raw_title).strip(" ._") or "任务"
    filename = f"{safe_title}_笔记.md"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return Response(content=note.content.encode("utf-8"), media_type="text/markdown; charset=utf-8", headers=headers)
