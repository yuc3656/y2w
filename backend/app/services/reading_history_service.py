"""阅读历史写入、裁剪和检索。"""

from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import DocItem, DocLibrary, ReviewStatus
from app.models.reading_history import ReadingHistory
from app.models.task import TaskStatus, TranscribeTask
from app.models.user import SysUser, UserType
from app.services.task_access_service import check_task_read_access


VALID_READER_SORTS = {"created", "title", "custom"}


def _resolved_item(
    db: Session,
    task_id: str,
    library_id: int | None,
    item_id: int | None,
) -> DocItem | None:
    if item_id is not None:
        item = db.query(DocItem).filter(DocItem.id == item_id).first()
        if not item or item.task_id != task_id:
            raise HTTPException(status_code=400, detail="阅读文档上下文无效")
        if library_id is not None and item.library_id != library_id:
            raise HTTPException(status_code=400, detail="阅读文档与文档库不匹配")
        return item
    if library_id is not None:
        item = db.query(DocItem).filter(
            DocItem.library_id == library_id,
            DocItem.task_id == task_id,
        ).first()
        if not item:
            raise HTTPException(status_code=400, detail="当前任务不在指定文档库中")
        return item
    return None


def record_reading(
    db: Session,
    user: SysUser,
    task_id: str,
    library_id: int | None = None,
    item_id: int | None = None,
    reader_sort: str | None = None,
) -> dict:
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="仅记录已完成文档的阅读历史")

    item = _resolved_item(db, task_id, library_id, item_id)
    resolved_library_id = item.library_id if item else None
    check_task_read_access(task, user, db, resolved_library_id)

    library = None
    if resolved_library_id is not None:
        library = db.query(DocLibrary).filter(DocLibrary.id == resolved_library_id).first()
        if not library or library.is_deleted:
            raise HTTPException(status_code=404, detail="文档库不存在")

    title = item.title if item else (task.smart_title or Path(task.original_filename).stem)
    now = datetime.now()
    normalized_sort = reader_sort if reader_sort in VALID_READER_SORTS else None
    values = {
        "user_no": user.user_no,
        "task_id": task.task_id,
        "library_id": resolved_library_id,
        "item_id": item.id if item else None,
        "reader_sort": normalized_sort,
        "title_snapshot": title,
        "description_snapshot": item.description if item else None,
        "library_title_snapshot": library.title if library else None,
        "read_count": 1,
        "first_read_at": now,
        "last_read_at": now,
        "created_at": now,
        "updated_at": now,
    }
    statement = mysql_insert(ReadingHistory).values(**values)
    statement = statement.on_duplicate_key_update(
        library_id=statement.inserted.library_id,
        item_id=statement.inserted.item_id,
        reader_sort=statement.inserted.reader_sort,
        title_snapshot=statement.inserted.title_snapshot,
        description_snapshot=statement.inserted.description_snapshot,
        library_title_snapshot=statement.inserted.library_title_snapshot,
        read_count=ReadingHistory.read_count + 1,
        last_read_at=now,
        updated_at=now,
    )
    db.execute(statement)
    db.flush()

    overflow_ids = [
        row[0]
        for row in db.query(ReadingHistory.id)
        .filter(ReadingHistory.user_no == user.user_no)
        .order_by(ReadingHistory.last_read_at.desc(), ReadingHistory.id.desc())
        .offset(settings.history.max_records)
        .all()
    ]
    if overflow_ids:
        db.query(ReadingHistory).filter(ReadingHistory.id.in_(overflow_ids)).delete(
            synchronize_session=False
        )
    db.commit()
    return {"recorded": True, "task_id": task_id, "last_read_at": now.isoformat()}


def list_history(
    db: Session,
    user: SysUser,
    keyword: str = "",
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    query = (
        db.query(ReadingHistory, DocItem, DocLibrary, TranscribeTask)
        .join(TranscribeTask, TranscribeTask.task_id == ReadingHistory.task_id)
        .outerjoin(
            DocItem,
            and_(DocItem.id == ReadingHistory.item_id, DocItem.task_id == ReadingHistory.task_id),
        )
        .outerjoin(DocLibrary, DocLibrary.id == DocItem.library_id)
        .filter(ReadingHistory.user_no == user.user_no)
    )

    if user.user_type not in (UserType.ADMIN, UserType.TOP):
        query = query.filter(or_(
            TranscribeTask.user_no == user.user_no,
            and_(
                DocItem.id.isnot(None),
                DocLibrary.is_public.is_(True),
                DocLibrary.review_status == ReviewStatus.APPROVED,
                DocLibrary.is_deleted.is_(False),
            ),
        ))

    normalized_keyword = keyword.strip()[:100]
    if normalized_keyword:
        escaped_keyword = (
            normalized_keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        pattern = f"%{escaped_keyword}%"
        query = query.filter(or_(
            DocItem.title.like(pattern, escape="\\"),
            DocItem.description.like(pattern, escape="\\"),
            ReadingHistory.title_snapshot.like(pattern, escape="\\"),
            ReadingHistory.description_snapshot.like(pattern, escape="\\"),
        ))
    if start_at is not None:
        query = query.filter(ReadingHistory.last_read_at >= start_at)
    if end_at is not None:
        query = query.filter(ReadingHistory.last_read_at < end_at)

    total = query.count()
    rows = (
        query.order_by(ReadingHistory.last_read_at.desc(), ReadingHistory.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = []
    for history, doc_item, library, _task in rows:
        has_live_context = bool(
            doc_item
            and library
            and not library.is_deleted
            and doc_item.task_id == history.task_id
        )
        items.append({
            "id": history.id,
            "task_id": history.task_id,
            "library_id": library.id if has_live_context else None,
            "item_id": doc_item.id if has_live_context else None,
            "reader_sort": history.reader_sort if has_live_context else None,
            "title": doc_item.title if doc_item else history.title_snapshot,
            "description": (doc_item.description if doc_item else history.description_snapshot) or "",
            "library_title": library.title if has_live_context else history.library_title_snapshot,
            "read_count": history.read_count,
            "first_read_at": history.first_read_at.isoformat() if history.first_read_at else None,
            "last_read_at": history.last_read_at.isoformat() if history.last_read_at else None,
        })
    return {"total": total, "page": page, "page_size": page_size, "items": items}
