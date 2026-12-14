"""用户反馈业务逻辑。"""

import asyncio
import io
import logging
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import aiofiles
from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models.feedback import (
    FeedbackAttachment,
    FeedbackCategory,
    FeedbackMessage,
    FeedbackReadState,
    FeedbackSenderType,
    FeedbackStatus,
    UserFeedback,
)
from app.models.task import TranscribeTask
from app.models.user import SysUser, UserType

logger = logging.getLogger(__name__)

STAFF_TYPES = (UserType.ADMIN, UserType.TOP)
IMAGE_FORMATS = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}


def is_staff(user: SysUser) -> bool:
    return user.user_type in STAFF_TYPES


def normalize_text(value: str, field_name: str, minimum: int, maximum: int) -> str:
    cleaned = (value or "").strip()
    if len(cleaned) < minimum or len(cleaned) > maximum:
        raise HTTPException(status_code=422, detail=f"{field_name}长度需为{minimum}～{maximum}个字符")
    return cleaned


def validate_category(value: str) -> str:
    try:
        return FeedbackCategory(value).value
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="无效的反馈分类") from exc


def validate_status(value: str) -> str:
    try:
        return FeedbackStatus(value).value
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="无效的反馈状态") from exc


def check_create_rate_limit(db: Session, user: SysUser) -> None:
    if user.user_type == UserType.TOP:
        return
    now = datetime.now()
    minute_count = db.query(UserFeedback).filter(
        UserFeedback.user_no == user.user_no,
        UserFeedback.created_at >= now - timedelta(minutes=1),
    ).count()
    if minute_count >= 3:
        raise HTTPException(status_code=429, detail="反馈提交过于频繁，请稍后再试")
    day_count = db.query(UserFeedback).filter(
        UserFeedback.user_no == user.user_no,
        UserFeedback.created_at >= now - timedelta(days=1),
    ).count()
    if day_count >= 20:
        raise HTTPException(status_code=429, detail="今日反馈数量已达上限")


def check_reply_rate_limit(db: Session, user: SysUser) -> None:
    if user.user_type == UserType.TOP:
        return
    count = db.query(FeedbackMessage).filter(
        FeedbackMessage.sender_user_no == user.user_no,
        FeedbackMessage.created_at >= datetime.now() - timedelta(seconds=10),
    ).count()
    if count >= 5:
        raise HTTPException(status_code=429, detail="回复过于频繁，请稍后再试")


def generate_feedback_no(db: Session) -> str:
    prefix = date.today().strftime("FB%Y%m%d")
    for _ in range(5):
        candidate = f"{prefix}{secrets.token_hex(4).upper()}"
        exists = db.query(UserFeedback.id).filter(UserFeedback.feedback_no == candidate).first()
        if not exists:
            return candidate
    raise HTTPException(status_code=503, detail="反馈编号生成失败，请重试")


def build_task_snapshot(db: Session, user: SysUser, task_id: str | None) -> tuple[str | None, dict | None]:
    if not task_id:
        return None, None
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="关联任务不存在")
    if task.user_no != user.user_no:
        raise HTTPException(status_code=404, detail="关联任务不存在")
    return task.task_id, {
        "task_id": task.task_id,
        "title": task.smart_title or task.original_filename,
        "original_filename": task.original_filename,
        "status": task.status.value if task.status else None,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "asr_model": task.asr_model,
        "error_message": (task.error_message or "")[:2000] or None,
    }


def get_feedback_for_user(db: Session, feedback_no: str, user: SysUser) -> UserFeedback:
    feedback = db.query(UserFeedback).filter(UserFeedback.feedback_no == feedback_no).first()
    if not feedback or (not is_staff(user) and feedback.user_no != user.user_no):
        raise HTTPException(status_code=404, detail="反馈不存在")
    return feedback


async def create_feedback_entry(
    db: Session,
    user: SysUser,
    *,
    category: str,
    title: str,
    content: str,
    related_task_id: str | None = None,
    files: list[UploadFile] | None = None,
) -> tuple[UserFeedback, FeedbackMessage]:
    """创建一条反馈（含首条消息与附件）。

    **路由与站内助手共用这一处实现**：频控、分类校验、长度校验、关联任务归属、
    编号生成、已读位置全在这一条链上，避免"助手提交的反馈绕过某项规则"。
    关联任务必须是用户自己的（`build_task_snapshot` 内校验）。

    Returns:
        (feedback, 首条消息)
    """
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
        db.refresh(message)
    except Exception:
        db.rollback()
        await asyncio.to_thread(cleanup_paths, saved_paths)
        raise

    logger.info(
        "创建反馈: feedback_no=%s, user_no=%s, category=%s", feedback.feedback_no, user.user_no, category_value
    )
    return feedback, message


def feedback_alert_payload(feedback: UserFeedback, message: FeedbackMessage) -> dict:
    """给 `send_feedback_alert` 的入参，路由与助手共用。"""
    return {
        "feedback_no": feedback.feedback_no,
        "category": feedback.category,
        "user_no": feedback.user_no,
        "title": feedback.title,
        "related_task_id": feedback.related_task_id,
        "content": message.content,
        "created_at": feedback.created_at,
    }


def list_feedback_for_user(
    db: Session,
    user: SysUser,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    category: str | None = None,
    keyword: str | None = None,
    unread_only: bool = False,
) -> dict:
    """分页查询反馈。**路由与站内助手共用**：普通用户只看自己的，staff 看全部。

    排序刻意与前端一致：等管理员处理的排前面，再按最后一条消息时间倒序。
    """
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

    if unread_only:
        unread_ids = _unread_messages(db, user).with_entities(FeedbackMessage.feedback_id)
        query = query.filter(UserFeedback.id.in_(unread_ids))
    total = query.count()
    priority = case((UserFeedback.status == FeedbackStatus.WAITING_ADMIN.value, 0), else_=1)
    items = (
        query.order_by(priority, UserFeedback.last_message_at.desc(), UserFeedback.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    # 一次统计本页全部会话，避免序列化时逐条查已读位置和消息数。
    counts = {}
    if items:
        counts = dict(
            _unread_messages(db, user)
            .filter(FeedbackMessage.feedback_id.in_([item.id for item in items]))
            .with_entities(FeedbackMessage.feedback_id, func.count(FeedbackMessage.id))
            .group_by(FeedbackMessage.feedback_id)
            .all()
        )
    creator_map: dict[int, SysUser] = {}
    if is_staff(user):
        user_nos = {item.user_no for item in items}
        creators = db.query(SysUser).filter(SysUser.user_no.in_(user_nos)).all() if user_nos else []
        creator_map = {creator.user_no: creator for creator in creators}
    return {
        "items": [
            serialize_feedback(db, item, user, creator_map.get(item.user_no), unread=counts.get(item.id, 0))
            for item in items
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_read_state(db: Session, feedback_id: int, user_no: int) -> FeedbackReadState | None:
    return db.query(FeedbackReadState).filter(
        FeedbackReadState.feedback_id == feedback_id,
        FeedbackReadState.user_no == user_no,
    ).first()


def mark_read(db: Session, feedback: UserFeedback, user_no: int, message_id: int) -> int:
    max_message = db.query(func.max(FeedbackMessage.id)).filter(
        FeedbackMessage.feedback_id == feedback.id,
        FeedbackMessage.id <= message_id,
    ).scalar()
    if max_message is None:
        raise HTTPException(status_code=422, detail="已读消息不属于当前反馈")
    state = get_read_state(db, feedback.id, user_no)
    if not state:
        state = FeedbackReadState(
            feedback_id=feedback.id,
            user_no=user_no,
            last_read_message_id=max_message,
        )
        db.add(state)
    elif max_message > state.last_read_message_id:
        state.last_read_message_id = max_message
    return state.last_read_message_id


def _unread_messages(db: Session, user: SysUser):
    """列表、详情、未读筛选和页眉角标共用同一套阅读者规则。"""
    query = db.query(FeedbackMessage).join(
        UserFeedback, UserFeedback.id == FeedbackMessage.feedback_id
    ).outerjoin(
        FeedbackReadState,
        and_(
            FeedbackReadState.feedback_id == UserFeedback.id,
            FeedbackReadState.user_no == user.user_no,
        ),
    ).filter(
        FeedbackMessage.id > func.coalesce(FeedbackReadState.last_read_message_id, 0)
    )
    if is_staff(user):
        query = query.filter(FeedbackMessage.sender_user_no != user.user_no)
    else:
        query = query.filter(
            UserFeedback.user_no == user.user_no,
            FeedbackMessage.sender_type == FeedbackSenderType.ADMIN.value,
        )
    return query


def unread_count(db: Session, feedback: UserFeedback, user: SysUser) -> int:
    return _unread_messages(db, user).filter(FeedbackMessage.feedback_id == feedback.id).count()


def total_unread_count(db: Session, user: SysUser) -> int:
    return _unread_messages(db, user).with_entities(func.count(FeedbackMessage.id)).scalar()


def serialize_feedback(
    db: Session, feedback: UserFeedback, user: SysUser, creator: SysUser | None = None,
    *, unread: int | None = None,
) -> dict:
    result = {
        "feedback_no": feedback.feedback_no,
        "user_no": feedback.user_no,
        "category": feedback.category,
        "title": feedback.title,
        "related_task_id": feedback.related_task_id,
        "task_snapshot": feedback.task_snapshot,
        "status": feedback.status,
        "last_sender_type": feedback.last_sender_type,
        "last_message_id": feedback.last_message_id,
        "last_message_at": feedback.last_message_at.isoformat() if feedback.last_message_at else None,
        "created_at": feedback.created_at.isoformat() if feedback.created_at else None,
        "updated_at": feedback.updated_at.isoformat() if feedback.updated_at else None,
        "unread_count": unread if unread is not None else unread_count(db, feedback, user),
        "is_owner": feedback.user_no == user.user_no,
        "can_manage": is_staff(user),
    }
    if is_staff(user) and creator:
        result["user_display_name"] = creator.display_name or creator.username
        result["user_username"] = creator.username
    return result


def attachment_dict(attachment: FeedbackAttachment, feedback_no: str) -> dict:
    return {
        "id": attachment.id,
        "filename": attachment.original_filename,
        "mime_type": attachment.mime_type,
        "file_size": attachment.file_size,
        "url": f"/api/feedback/{feedback_no}/attachments/{attachment.id}",
    }


def serialize_messages(db: Session, messages: list[FeedbackMessage], feedback_no: str) -> list[dict]:
    if not messages:
        return []
    message_ids = [message.id for message in messages]
    attachments = db.query(FeedbackAttachment).filter(
        FeedbackAttachment.message_id.in_(message_ids)
    ).order_by(FeedbackAttachment.id.asc()).all()
    by_message: dict[int, list[dict]] = {}
    for item in attachments:
        by_message.setdefault(item.message_id, []).append(attachment_dict(item, feedback_no))
    return [{
        "id": message.id,
        "sender_user_no": message.sender_user_no,
        "sender_type": message.sender_type,
        "content": message.content,
        "created_at": message.created_at.isoformat() if message.created_at else None,
        "attachments": by_message.get(message.id, []),
    } for message in messages]


def _validate_image(data: bytes) -> tuple[str, str]:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            width, height = image.size
            image.verify()
        if image_format not in IMAGE_FORMATS:
            raise HTTPException(status_code=400, detail="截图仅支持 JPEG、PNG、WebP")
        if width * height > 40_000_000:
            raise HTTPException(status_code=400, detail="截图像素尺寸过大")
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail="无法识别截图内容") from exc

    return IMAGE_FORMATS[image_format]


async def save_attachments(
    db: Session,
    files: list[UploadFile],
    message_id: int,
    feedback_no: str,
) -> list[Path]:
    real_files = [item for item in files if item and item.filename]
    if len(real_files) > settings.feedback.max_attachments:
        raise HTTPException(status_code=400, detail=f"最多上传{settings.feedback.max_attachments}张截图")
    if not real_files:
        return []

    max_bytes = settings.feedback.max_attachment_mb * 1024 * 1024
    now = date.today()
    directory = settings.storage.feedback_dir / str(now.year) / f"{now.month:02d}" / f"{now.day:02d}" / feedback_no
    await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
    written: list[Path] = []

    try:
        for upload in real_files:
            data = await upload.read(max_bytes + 1)
            if not data:
                raise HTTPException(status_code=400, detail="截图文件为空")
            if len(data) > max_bytes:
                raise HTTPException(status_code=413, detail=f"单张截图不能超过{settings.feedback.max_attachment_mb} MiB")
            mime_type, extension = await asyncio.to_thread(_validate_image, data)
            destination = directory / f"{uuid4().hex}{extension}"
            written.append(destination)
            async with aiofiles.open(destination, "wb") as output:
                await output.write(data)

            original_name = Path(upload.filename or "image").name.replace("\x00", "")[:255] or "image"
            db.add(FeedbackAttachment(
                message_id=message_id,
                original_filename=original_name,
                storage_path=str(destination),
                mime_type=mime_type,
                file_size=len(data),
            ))
        return written
    except Exception:
        await asyncio.to_thread(cleanup_paths, written)
        raise


def cleanup_paths(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("清理反馈截图失败: %s", path)
