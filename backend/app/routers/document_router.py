"""文档库 API 路由"""

import logging
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import SysUser, UserType
from app.routers.auth_router import get_current_user_dep, get_optional_user_dep
from app.services.document_service import (
    create_library, update_library, soft_delete_library,
    get_library_detail, list_my_libraries, list_shared_libraries,
    pin_library, update_library_sort,
    add_item, list_items, list_reader_items, update_item, delete_item,
    pin_item, update_item_sort,
    bookmark_library, remove_bookmark, list_bookmarks,
    list_my_reviews, list_pending_reviews, approve_review, reject_review,
    search_completed_tasks, search_libraries,
    download_cover_from_oss,
)
from app.services.captcha_service import verify_captcha
from app.services import oss_service
from app.services.document_search_service import (
    SearchUnavailableError,
    search_documents as search_document_entries,
)

from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/documents", tags=["文档库"])


@router.get("/search", summary="搜索可访问的文档")
async def search_documents_endpoint(
    keyword: str = Query(..., min_length=1, max_length=100, description="搜索关键词"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    """搜索可访问文档和未归档转写；管理员可搜索全部内容。"""
    viewer_no = user.user_no if user else None
    logger.info(
        "搜索文档: keyword_length=%s, page=%s, viewer=%s",
        len(keyword.strip()), page, viewer_no or "anonymous",
    )
    try:
        return search_document_entries(db, keyword, user, page, page_size)
    except SearchUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/covers/{year}/{month}/{filename}")
def serve_cover(year: str, month: str, filename: str):
    """提供封面图片"""
    logger.info(f"获取封面: {year}/{month}/{filename}")
    path = settings.storage.covers_dir / year / month / filename
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(str(path))


def _check_not_guest(user: SysUser):
    if user.user_type == UserType.GUEST:
        raise HTTPException(status_code=403, detail="请注册正式账号后使用文档库功能")


def _check_admin_or_top(user: SysUser):
    if user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="仅管理员可操作")


def _is_staff(user: Optional[SysUser]) -> bool:
    return bool(user and user.user_type in (UserType.ADMIN, UserType.TOP))


# ---------- Cover OSS Upload ----------

@router.post("/cover/oss-upload-url", summary="获取封面预签名上传URL")
async def get_cover_oss_upload_url(
    filename: str = Form(...),
    user: SysUser = Depends(get_current_user_dep),
):
    logger.info("获取封面预签名上传URL")
    _check_not_guest(user)
    if not settings.oss.is_configured:
        raise HTTPException(status_code=500, detail="OSS 未配置")
    import uuid
    ext = Path(filename).suffix or ".jpg"
    object_key = f"covers/{date.today().year}/{date.today().month:02d}/{date.today().day:02d}/{uuid.uuid4().hex}{ext}"
    url = oss_service.generate_signed_put_url(object_key, expires=600)
    return {"oss_upload_url": url, "oss_key": object_key}


# ---------- Library ----------

@router.post("/libraries", summary="创建文档库")
async def create_library_endpoint(
    title: str = Form(...),
    description: str = Form(""),
    is_public: bool = Form(False),
    captcha_verify_param: str = Form(""),
    cover: UploadFile | None = File(None),
    oss_cover_key: str = Form(""),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"创建文档库: {title}, is_public={is_public}")
    _check_not_guest(user)
    if user.user_type != UserType.TOP and not verify_captcha(captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")
    if oss_cover_key:
        cover_data, ext = download_cover_from_oss(oss_cover_key)
    elif cover:
        cover_data = await cover.read()
        ext = Path(cover.filename).suffix if cover.filename else ""
    else:
        cover_data, ext = None, ""
    lib = create_library(db, user.user_no, title, description, is_public, cover_data, ext)
    logger.info(f"文档库创建完成: lib_id={lib.id}")
    if lib.review_status.value == "pending":
        return {
            "library": lib.to_dict(),
            "review_pending": True,
            "message": "文档库已创建，正在等待内容审核（审核期间仅自己可见）",
        }
    return {"library": lib.to_dict(), "message": "文档库创建成功"}


@router.put("/libraries/{lib_id}", summary="编辑文档库")
async def update_library_endpoint(
    lib_id: int,
    title: str | None = Form(None),
    description: str | None = Form(None),
    is_public: bool | None = Form(None),
    captcha_verify_param: str = Form(""),
    cover: UploadFile | None = File(None),
    oss_cover_key: str = Form(""),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"编辑文档库: lib_id={lib_id}")
    if user.user_type != UserType.TOP and not verify_captcha(captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")
    kwargs = {}
    if title is not None:
        kwargs["title"] = title
    if description is not None:
        kwargs["description"] = description
    if is_public is not None:
        kwargs["is_public"] = is_public
    if oss_cover_key:
        kwargs["cover_data"], kwargs["cover_ext"] = download_cover_from_oss(oss_cover_key)
    elif cover:
        kwargs["cover_data"] = await cover.read()
        kwargs["cover_ext"] = Path(cover.filename).suffix if cover.filename else ""
    lib = update_library(db, lib_id, user.user_no, **kwargs)
    logger.info(f"文档库已更新: lib_id={lib_id}")
    return {"library": lib.to_dict(), "message": "文档库已更新"}


@router.get("/libraries", summary="我的文档库列表")
async def my_libraries(
    page: int = 1, page_size: int = 20,
    sort_by: str = Query("created", description="created/title/doc_count/custom"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"获取文档库列表: page={page}, sort_by={sort_by}")
    return list_my_libraries(db, user.user_no, page, page_size, sort_by)


@router.get("/libraries/shared", summary="共享文档库列表")
async def shared_libraries(
    page: int = 1, page_size: int = 20,
    sort_by: str = Query("created", description="created/title/doc_count"),
    db: Session = Depends(get_db),
):
    logger.info(f"获取共享文档库: page={page}, sort_by={sort_by}")
    return list_shared_libraries(db, page, page_size, sort_by)


@router.get("/libraries/search", summary="搜索共享文档库")
async def search_shared(
    keyword: str = Query(..., description="搜索关键词"),
    page: int = 1, page_size: int = 20,
    db: Session = Depends(get_db),
):
    logger.info(f"搜索文档库: keyword={keyword}")
    return search_libraries(db, keyword, page, page_size)


@router.get("/libraries/{lib_id}", summary="文档库详情")
async def library_detail(
    lib_id: int,
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"获取文档库详情: lib_id={lib_id}")
    return get_library_detail(
        db, lib_id, user.user_no if user else None, _is_staff(user)
    )


@router.delete("/libraries/{lib_id}", summary="删除文档库")
async def delete_library(
    lib_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"删除文档库: lib_id={lib_id}")
    soft_delete_library(db, lib_id, user.user_no)
    logger.info(f"文档库已删除: lib_id={lib_id}")
    return {"message": "文档库已删除"}


@router.post("/libraries/{lib_id}/pin", summary="置顶/取消置顶文档库")
async def pin_library_endpoint(
    lib_id: int,
    pinned: bool = Query(True),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"置顶文档库: lib_id={lib_id}, pinned={pinned}")
    pin_library(db, lib_id, user.user_no, pinned)
    return {"message": "已置顶" if pinned else "已取消置顶"}


@router.put("/libraries/{lib_id}/sort", summary="更新文档库排序")
async def sort_library(
    lib_id: int,
    sort_order: int = Query(...),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"更新文档库排序: lib_id={lib_id}, sort_order={sort_order}")
    update_library_sort(db, lib_id, user.user_no, sort_order)
    return {"message": "排序已更新"}


# ---------- Item ----------

@router.post("/libraries/{lib_id}/items", summary="从转写任务添加文档")
async def add_item_endpoint(
    lib_id: int,
    task_id: str = Form(...),
    title_type: str = Form("smart"),
    custom_title: str = Form(""),
    description: str = Form(""),
    captcha_verify_param: str = Form(""),
    cover: UploadFile | None = File(None),
    oss_cover_key: str = Form(""),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"添加文档到库: lib_id={lib_id}, task_id={task_id}")
    _check_not_guest(user)
    if user.user_type != UserType.TOP and not verify_captcha(captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")
    if oss_cover_key:
        cover_data, ext = download_cover_from_oss(oss_cover_key)
    elif cover:
        cover_data = await cover.read()
        ext = Path(cover.filename).suffix if cover.filename else ""
    else:
        cover_data, ext = None, ""
    item = add_item(db, lib_id, user.user_no, task_id, title_type, custom_title, description, cover_data, ext)
    logger.info(f"文档已添加: item_id={item.id}, lib_id={lib_id}")
    return {"item": item.to_dict(), "message": "文档已添加"}


@router.get("/libraries/{lib_id}/items", summary="文档库内文档列表")
async def item_list(
    lib_id: int,
    page: int = 1, page_size: int = 50,
    sort_by: str = Query("created", description="created/title/custom"),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"获取文档列表: lib_id={lib_id}, page={page}")
    return list_items(
        db,
        lib_id,
        user.user_no if user else None,
        page,
        page_size,
        sort_by,
        is_staff=_is_staff(user),
    )


@router.get("/libraries/{lib_id}/reader-items", summary="连续阅读轻量目录")
async def reader_item_list(
    lib_id: int,
    sort_by: str = Query("title", description="created/title/custom"),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    logger.info("获取连续阅读目录: lib_id=%s, sort_by=%s", lib_id, sort_by)
    return list_reader_items(
        db,
        lib_id,
        user.user_no if user else None,
        sort_by,
        is_staff=_is_staff(user),
    )


@router.put("/items/{item_id}", summary="编辑文档元数据")
async def edit_item(
    item_id: int,
    title: str | None = Form(None),
    title_type: str | None = Form(None),
    custom_title: str = Form(""),
    description: str | None = Form(None),
    captcha_verify_param: str = Form(""),
    cover: UploadFile | None = File(None),
    oss_cover_key: str = Form(""),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"编辑文档: item_id={item_id}")
    _check_not_guest(user)
    if user.user_type != UserType.TOP and not verify_captcha(captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")
    kwargs = {}
    if title is not None and title != '':
        kwargs["title"] = title
    if title_type is not None and title_type != '':
        kwargs["title_type"] = title_type
    if custom_title:
        kwargs["custom_title"] = custom_title
    if description is not None and description != '':
        kwargs["description"] = description
    if oss_cover_key:
        kwargs["cover_data"], kwargs["cover_ext"] = download_cover_from_oss(oss_cover_key)
    elif cover:
        kwargs["cover_data"] = await cover.read()
        kwargs["cover_ext"] = Path(cover.filename).suffix if cover.filename else ""
    item = update_item(db, item_id, user.user_no, **kwargs)
    logger.info(f"文档已更新: item_id={item_id}")
    return {"item": item.to_dict(), "message": "文档已更新"}


@router.delete("/items/{item_id}", summary="从文档库移除文档")
async def remove_item(
    item_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"删除文档: item_id={item_id}")
    _check_not_guest(user)
    result = delete_item(db, item_id, user.user_no)
    logger.info(f"文档已删除: item_id={item_id}")
    return {"message": "文档已移除", **result}


@router.post("/items/{item_id}/pin", summary="置顶/取消置顶文档")
async def pin_item_endpoint(
    item_id: int,
    pinned: bool = Query(True),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"置顶文档: item_id={item_id}, pinned={pinned}")
    pin_item(db, item_id, user.user_no, pinned)
    return {"message": "已置顶" if pinned else "已取消置顶"}


@router.put("/items/{item_id}/sort", summary="更新文档排序")
async def sort_item(
    item_id: int,
    sort_order: int = Query(...),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"更新文档排序: item_id={item_id}, sort_order={sort_order}")
    update_item_sort(db, item_id, user.user_no, sort_order)
    return {"message": "排序已更新"}


# ---------- Bookmark ----------

@router.post("/libraries/{lib_id}/bookmark", summary="收藏文档库")
async def add_bookmark(
    lib_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"收藏文档库: lib_id={lib_id}")
    _check_not_guest(user)
    bookmark_library(db, lib_id, user.user_no)
    logger.info(f"收藏成功: lib_id={lib_id}")
    return {"message": "已收藏"}


@router.delete("/libraries/{lib_id}/bookmark", summary="取消收藏")
async def del_bookmark(
    lib_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"取消收藏: lib_id={lib_id}")
    remove_bookmark(db, lib_id, user.user_no)
    logger.info(f"已取消收藏: lib_id={lib_id}")
    return {"message": "已取消收藏"}


@router.get("/bookmarks", summary="我的收藏列表")
async def my_bookmarks(
    page: int = 1, page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"获取收藏列表: page={page}")
    return list_bookmarks(db, user.user_no, page, page_size)


# ---------- Review ----------

@router.get("/reviews/my", summary="我发起的审核")
async def my_reviews(
    page: int = 1, page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info("获取我发起的审核")
    return list_my_reviews(db, user.user_no, page, page_size)


@router.get("/reviews/pending", summary="待我审批（管理员）")
async def pending_reviews(
    page: int = 1, page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info("获取待审批列表")
    _check_admin_or_top(user)
    return list_pending_reviews(db, page, page_size)


@router.post("/reviews/{review_id}/approve", summary="审核通过")
async def do_approve(
    review_id: int,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"审核通过: review_id={review_id}")
    _check_admin_or_top(user)
    approve_review(db, review_id, user.user_no)
    logger.info(f"审核已通过: review_id={review_id}")
    return {"message": "已审核通过"}


@router.post("/reviews/{review_id}/reject", summary="审核驳回")
async def do_reject(
    review_id: int,
    reason: str = Query(..., description="驳回原因"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"审核驳回: review_id={review_id}")
    _check_admin_or_top(user)
    reject_review(db, review_id, user.user_no, reason)
    logger.info(f"审核已驳回: review_id={review_id}")
    return {"message": "已驳回"}


# ---------- Task search ----------

@router.get("/tasks/search", summary="搜索已完成转写任务")
async def search_tasks(
    keyword: str = Query(""),
    date_from: str = Query(""),
    date_to: str = Query(""),
    page: int = 1, page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    logger.info(f"搜索转写任务: keyword={keyword}, date_from={date_from}, date_to={date_to}")
    return search_completed_tasks(db, user.user_no, keyword, date_from, date_to, page, page_size)
