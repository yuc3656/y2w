"""用户反馈中心 API。"""

import logging
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import case, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.feedback import (
    FeedbackAttachment,
    FeedbackMessage,
    FeedbackSenderType,
    FeedbackStatus,
    UserFeedback,
)
from app.models.task import TranscribeTask
from app.models.user import SysUser
from app.routers.auth_router import get_current_user_dep
from app.services.email_service import send_feedback_alert
from app.services.feedback_service import (
    build_task_snapshot,
    check_create_rate_limit,
    check_reply_rate_limit,
    cleanup_paths,
    generate_feedback_no,
    get_feedback_for_user,
    is_staff,
    mark_read,
    normalize_text,
    save_attachments,
    serialize_feedback,
    serialize_messages,
    total_unread_count,
    validate_category,
    validate_status,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/feedback", tags=["用户反馈"])


class ReadRequest(BaseModel):
    last_read_message_id: int


class StatusRequest(BaseModel):
    status: str


@router.get("/config", summary="获取反馈公开配置")
async def get_feedback_config(user: SysUser = Depends(get_current_user_dep)):
    admin_wechat = settings.feedback.admin_wechat
    if admin_wechat.startswith("${"):
        admin_wechat = ""
    return {
        "admin_wechat": admin_wechat,
        "max_attachments": settings.feedback.max_attachments,
        "max_attachment_mb": settings.feedback.max_attachment_mb,
    }


@router.get("/unread-count", summary="获取反馈未读数")
async def get_total_unread_count(
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    return {"unread_count": total_unread_count(db, user)}


@router.get("/my-tasks", summary="获取可关联的本人任务")
async def get_my_feedback_tasks(
    keyword: str | None = Query(None, max_length=100),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    query = db.query(TranscribeTask).filter(TranscribeTask.user_no == user.user_no)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        query = query.filter(or_(
            TranscribeTask.task_id.like(pattern),
            TranscribeTask.smart_title.like(pattern),
            TranscribeTask.original_filename.like(pattern),
        ))
    tasks = query.order_by(TranscribeTask.created_at.desc()).limit(50).all()
    return {"items": [{
        "task_id": task.task_id,
        "title": task.smart_title or task.original_filename,
        "status": task.status.value if task.status else None,
        "error_message": task.error_message,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    } for task in tasks]}


@router.get("", summary="分页查询反馈")
async def list_feedback(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    status: str | None = Query(None),
    category: str | None = Query(None),
    keyword: str | None = Query(None, max_length=100),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    query = db.query(UserFeedback)
    if not is_staff(user):
        query = query.filter(UserFeedback.user_no == user.user_no)
    if status:
        query = query.filter(UserFeedback.status == validate_status(status))
    if category:
        query = query.filter(UserFeedback.category == validate_category(category))
    if keyword and keyword.strip():
        value = keyword.strip()
        filters = [
            UserFeedback.feedback_no.like(f"%{value}%"),
            UserFeedback.title.like(f"%{value}%"),
            UserFeedback.related_task_id.like(f"%{value}%"),
        ]
        if is_staff(user) and value.isdigit():
            filters.append(UserFeedback.user_no == int(value))
        query = query.filter(or_(*filters))

    total = query.count()
    priority = case((UserFeedback.status == FeedbackStatus.WAITING_ADMIN.value, 0), else_=1)
    items = query.order_by(priority, UserFeedback.last_message_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    creator_map = {}
    if is_staff(user):
        user_nos = {item.user_no for item in items}
        creators = db.query(SysUser).filter(SysUser.user_no.in_(user_nos)).all() if user_nos else []
        creator_map = {creator.user_no: creator for creator in creators}
    return {
        "items": [serialize_feedback(db, item, user, creator_map.get(item.user_no)) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201, summary="新建反馈")
async def create_feedback(
    background_tasks: BackgroundTasks,
    category: str = Form(...),
    title: str = Form(...),
    content: str = Form(...),
    related_task_id: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    check_create_rate_limit(db, user)
    category_value = validate_category(category)
    title_value = normalize_text(title, "标题", 2, 100)
    content_value = normalize_text(content, "问题描述", 2, 5000)
    task_id, task_snapshot = build_task_snapshot(db, user, related_task_id)
    feedback_no = generate_feedback_no(db)
    now = datetime.now()
    saved_paths: list[Path] = []

    try:
        feedback = UserFeedback(
            feedback_no=feedback_no,
            user_no=user.user_no,
            category=category_value,
            title=title_value,
            related_task_id=task_id,
            task_snapshot=task_snapshot,
            status=FeedbackStatus.WAITING_ADMIN.value,
            last_sender_type=FeedbackSenderType.USER.value,
            last_message_at=now,
        )
        db.add(feedback)
        db.flush()
        message = FeedbackMessage(
            feedback_id=feedback.id,
            sender_user_no=user.user_no,
            sender_type=FeedbackSenderType.USER.value,
            content=content_value,
            created_at=now,
        )
        db.add(message)
        db.flush()
        saved_paths = await save_attachments(db, files or [], message.id, feedback_no)
        feedback.last_message_id = message.id
        mark_read(db, feedback, user.user_no, message.id)
        db.commit()
        db.refresh(feedback)
    except Exception:
        db.rollback()
        cleanup_paths(saved_paths)
        raise

    background_tasks.add_task(send_feedback_alert, {
        "feedback_no": feedback.feedback_no,
        "category": feedback.category,
        "user_no": user.user_no,
        "title": feedback.title,
        "related_task_id": feedback.related_task_id,
        "content": content_value,
        "created_at": feedback.created_at,
    })
    logger.info("创建反馈: feedback_no=%s, user_no=%s", feedback.feedback_no, user.user_no)
    return serialize_feedback(db, feedback, user, user)


@router.get("/{feedback_no}", summary="获取反馈详情")
async def get_feedback_detail(
    feedback_no: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    feedback = get_feedback_for_user(db, feedback_no, user)
    creator = db.query(SysUser).filter(SysUser.user_no == feedback.user_no).first()
    return serialize_feedback(db, feedback, user, creator)


@router.get("/{feedback_no}/messages", summary="增量获取反馈消息")
async def get_feedback_messages(
    feedback_no: str,
    after_id: int = Query(0, ge=0),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    feedback = get_feedback_for_user(db, feedback_no, user)
    messages = db.query(FeedbackMessage).filter(
        FeedbackMessage.feedback_id == feedback.id,
        FeedbackMessage.id > after_id,
    ).order_by(FeedbackMessage.id.asc()).limit(200).all()
    items = serialize_messages(db, messages, feedback.feedback_no)
    return {"items": items, "last_id": items[-1]["id"] if items else after_id}


@router.post("/{feedback_no}/messages", status_code=201, summary="回复反馈")
async def reply_feedback(
    feedback_no: str,
    content: str = Form(...),
    files: list[UploadFile] | None = File(None),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    feedback = get_feedback_for_user(db, feedback_no, user)
    check_reply_rate_limit(db, user)
    content_value = normalize_text(content, "回复内容", 1, 5000)
    sender_type = FeedbackSenderType.ADMIN.value if is_staff(user) else FeedbackSenderType.USER.value
    now = datetime.now()
    saved_paths: list[Path] = []

    try:
        message = FeedbackMessage(
            feedback_id=feedback.id,
            sender_user_no=user.user_no,
            sender_type=sender_type,
            content=content_value,
            created_at=now,
        )
        db.add(message)
        db.flush()
        saved_paths = await save_attachments(db, files or [], message.id, feedback.feedback_no)
        feedback.last_message_id = message.id
        feedback.last_message_at = now
        feedback.last_sender_type = sender_type
        feedback.status = (
            FeedbackStatus.WAITING_USER.value
            if sender_type == FeedbackSenderType.ADMIN.value
            else FeedbackStatus.WAITING_ADMIN.value
        )
        mark_read(db, feedback, user.user_no, message.id)
        db.commit()
        db.refresh(message)
    except Exception:
        db.rollback()
        cleanup_paths(saved_paths)
        raise

    logger.info("回复反馈: feedback_no=%s, user_no=%s, sender_type=%s", feedback_no, user.user_no, sender_type)
    return serialize_messages(db, [message], feedback.feedback_no)[0]


@router.put("/{feedback_no}/read", summary="更新反馈已读位置")
async def update_feedback_read_state(
    feedback_no: str,
    payload: ReadRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    feedback = get_feedback_for_user(db, feedback_no, user)
    last_read = mark_read(db, feedback, user.user_no, payload.last_read_message_id)
    db.commit()
    return {"last_read_message_id": last_read}


@router.patch("/{feedback_no}/status", summary="修改反馈状态")
async def update_feedback_status(
    feedback_no: str,
    payload: StatusRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="仅管理员可以修改反馈状态")
    feedback = get_feedback_for_user(db, feedback_no, user)
    feedback.status = validate_status(payload.status)
    db.commit()
    db.refresh(feedback)
    logger.info("修改反馈状态: feedback_no=%s, status=%s, user_no=%s", feedback_no, feedback.status, user.user_no)
    creator = db.query(SysUser).filter(SysUser.user_no == feedback.user_no).first()
    return serialize_feedback(db, feedback, user, creator)


@router.get("/{feedback_no}/attachments/{attachment_id}", summary="查看反馈截图")
async def get_feedback_attachment(
    feedback_no: str,
    attachment_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    feedback = get_feedback_for_user(db, feedback_no, user)
    attachment = db.query(FeedbackAttachment).join(
        FeedbackMessage, FeedbackMessage.id == FeedbackAttachment.message_id
    ).filter(
        FeedbackAttachment.id == attachment_id,
        FeedbackMessage.feedback_id == feedback.id,
    ).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="截图不存在")
    path = Path(attachment.storage_path).resolve()
    base = settings.storage.feedback_dir.resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise HTTPException(status_code=404, detail="截图文件不存在")
    return FileResponse(path, media_type=attachment.mime_type, filename=attachment.original_filename)
