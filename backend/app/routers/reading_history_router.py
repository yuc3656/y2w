"""用户阅读历史 API。"""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.config import settings
from app.models.user import SysUser
from app.routers.auth_router import get_current_user_dep
from app.services.reading_history_service import list_history, record_reading


router = APIRouter(prefix="/api/history", tags=["阅读历史"])


class RecordReadingRequest(BaseModel):
    library_id: int | None = None
    item_id: int | None = None
    reader_sort: str | None = None


@router.put("/{task_id}", summary="记录文档阅读历史")
async def record_history(
    task_id: str,
    payload: RecordReadingRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    return record_reading(
        db,
        user,
        task_id,
        library_id=payload.library_id,
        item_id=payload.item_id,
        reader_sort=payload.reader_sort,
    )


@router.get("", summary="查询我的阅读历史")
async def get_history(
    keyword: str = Query("", max_length=100),
    start_at: datetime | None = Query(None),
    end_at: datetime | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    return list_history(db, user, keyword, start_at, end_at, page, page_size)


@router.get("/recent", summary="查询最近阅读历史")
async def get_recent_history(
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    return list_history(
        db,
        user,
        page=1,
        page_size=settings.history.preview_size,
    )
