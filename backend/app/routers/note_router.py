"""转写任务 Markdown 笔记 API。"""

import logging
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.task import TaskStatus, TranscribeTask
from app.models.user import SysUser
from app.routers.auth_router import get_current_user_dep, get_optional_user_dep
from app.services.note_service import (
    NoteAlreadyExistsError,
    NoteVersionConflictError,
    create_note,
    delete_note,
    get_note,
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


def _get_completed_task(db: Session, task_id: str) -> TranscribeTask:
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="只有已完成任务可以使用笔记")
    return task


def _note_response(note, can_edit: bool) -> dict:
    if not note:
        return {
            "exists": False,
            "content": None,
            "version": None,
            "created_at": None,
            "updated_at": None,
            "can_edit": can_edit,
        }
    result = note.to_dict()
    result["can_edit"] = can_edit
    return result


def _raise_content_error(exc: Exception) -> None:
    if isinstance(exc, OverflowError):
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    raise HTTPException(status_code=422, detail=str(exc)) from exc


def _raise_version_conflict() -> None:
    raise HTTPException(
        status_code=409,
        detail={"code": "NOTE_VERSION_CONFLICT", "message": "笔记已在其他页面更新，请加载最新内容"},
    )


@router.get("/{task_id}/note", summary="获取任务笔记")
async def get_task_note(
    task_id: str,
    lib_id: int | None = Query(None, description="从公开文档库访问时传入"),
    user: SysUser | None = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_read_access(task, user, db, lib_id)
    return _note_response(get_note(db, task_id), bool(user and task.user_no == user.user_no))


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
        note = create_note(db, task_id, payload.content)
    except NoteAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail="该任务已存在笔记") from exc
    except (ValueError, OverflowError) as exc:
        _raise_content_error(exc)
    logger.info("创建任务笔记: task_id=%s, version=%s, bytes=%s", task_id, note.version, len(payload.content.encode("utf-8")))
    return _note_response(note, True)


@router.put("/{task_id}/note", summary="编辑任务笔记")
async def update_task_note(
    task_id: str,
    payload: NoteUpdateRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_owner(task, user)
    try:
        note = update_note(db, task_id, payload.content, payload.version)
    except NoteVersionConflictError:
        logger.warning("任务笔记版本冲突: task_id=%s, submitted_version=%s", task_id, payload.version)
        _raise_version_conflict()
    except (ValueError, OverflowError) as exc:
        _raise_content_error(exc)
    if not note:
        raise HTTPException(status_code=404, detail="笔记不存在")
    logger.info("编辑任务笔记: task_id=%s, version=%s, bytes=%s", task_id, note.version, len(payload.content.encode("utf-8")))
    return _note_response(note, True)


@router.delete("/{task_id}/note", status_code=204, summary="删除任务笔记")
async def delete_task_note(
    task_id: str,
    version: int = Query(..., ge=1),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_owner(task, user)
    try:
        deleted = delete_note(db, task_id, version)
    except NoteVersionConflictError:
        logger.warning("删除任务笔记版本冲突: task_id=%s, submitted_version=%s", task_id, version)
        _raise_version_conflict()
    if not deleted:
        raise HTTPException(status_code=404, detail="笔记不存在")
    logger.info("删除任务笔记: task_id=%s, version=%s", task_id, version)
    return Response(status_code=204)


@router.get("/{task_id}/note/download", summary="下载任务笔记")
async def download_task_note(
    task_id: str,
    lib_id: int | None = Query(None, description="从公开文档库访问时传入"),
    user: SysUser | None = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    task = _get_completed_task(db, task_id)
    check_task_read_access(task, user, db, lib_id)
    note = get_note(db, task_id)
    if not note:
        raise HTTPException(status_code=404, detail="笔记不存在")

    raw_title = task.smart_title or task.original_filename.rsplit(".", 1)[0] or "任务"
    safe_title = re.sub(r'[<>:"/\\|?*\r\n]+', "_", raw_title).strip(" ._") or "任务"
    filename = f"{safe_title}_笔记.md"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return Response(content=note.content.encode("utf-8"), media_type="text/markdown; charset=utf-8", headers=headers)
