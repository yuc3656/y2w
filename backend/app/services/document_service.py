"""文档库服务 — 文档库 CRUD + 文档条目管理 + 收藏 + 审核 + 搜索"""

import json
import logging
import os
from datetime import datetime, date
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image
from sqlalchemy import desc, asc, and_
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import (
    DocLibrary, DocItem, DocBookmark, DocReview,
    ReviewStatus, ReviewType, TitleType,
)
from app.models.task import TranscribeTask, TaskStatus
from app.models.user import SysUser, UserType
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

COVER_SIZE = (640, 360)  # 16:9
ALLOWED_COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

# ---------- Meilisearch ----------

_meili_client = None

def _get_meili():
    global _meili_client
    if _meili_client is None:
        try:
            import meilisearch
            _meili_client = meilisearch.Client("http://127.0.0.1:7700", os.environ.get("Y2W_SEARCH_API_KEY"), timeout=3)
            # 快速探测连接
            _meili_client.health()
            # 确保索引存在（指定 primaryKey 避免推断冲突）
            try:
                _meili_client.create_index("doc_items", {"primaryKey": "id"})
            except Exception:
                pass
            idx = _meili_client.index("doc_items")
            idx.update_searchable_attributes(["title", "description"])
            idx.update_filterable_attributes(["library_id", "user_no"])
        except Exception:
            logger.warning("Meilisearch not available, search disabled")
            _meili_client = False
    return _meili_client if _meili_client is not False else None


def _sync_meili(item: DocItem, action: str = "add"):
    """同步 Meilisearch 索引"""
    client = _get_meili()
    if not client:
        return
    try:
        idx = client.index("doc_items")
        if action == "delete":
            idx.delete_document(str(item.id))
        else:
            idx.add_documents([{
                "id": str(item.id),
                "library_id": item.library_id,
                "title": item.title,
                "description": item.description or "",
                "task_id": item.task_id,
                "user_no": item.user_no,
                "created_at": int(item.created_at.timestamp()) if item.created_at else 0,
            }])
    except Exception as e:
        logger.warning(f"Meilisearch sync failed for item {item.id}: {e}")


def search_libraries(db: Session, keyword: str, page: int = 1, page_size: int = 20) -> dict:
    """在共享文档库中搜索"""
    client = _get_meili()
    if client:
        try:
            idx = client.index("doc_items")
            result = idx.search(keyword, {
                "limit": page_size,
                "offset": (page - 1) * page_size,
                "attributesToHighlight": ["title"],
            })
            item_ids = [int(hit["id"]) for hit in result.get("hits", [])]
            total = result.get("estimatedTotalHits", 0)
            if item_ids:
                # 根据匹配的 doc_item 找到对应文档库
                lib_ids = db.query(DocItem.library_id).filter(DocItem.id.in_(item_ids)).distinct().all()
                lib_ids = [r[0] for r in lib_ids]
                libs = db.query(DocLibrary).filter(
                    DocLibrary.id.in_(lib_ids),
                    DocLibrary.is_public == True,
                    DocLibrary.review_status == ReviewStatus.APPROVED,
                    DocLibrary.is_deleted == False,
                ).order_by(DocLibrary.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
                return {
                    "total": total, "page": page, "page_size": page_size,
                    "items": _attach_owner_names(db, libs),
                }
        except Exception as e:
            logger.warning(f"Meilisearch search failed, falling back: {e}")

    # Fallback: MySQL LIKE on library title + description
    like = f"%{keyword}%"
    query = db.query(DocLibrary).filter(
        DocLibrary.is_public == True,
        DocLibrary.review_status == ReviewStatus.APPROVED,
        DocLibrary.is_deleted == False,
        DocLibrary.doc_count > 0,
    ).filter(
        (DocLibrary.title.ilike(like)) | (DocLibrary.description.ilike(like))
    ).order_by(DocLibrary.created_at.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": _attach_owner_names(db, items),
    }


# ---------- Cover ----------

def _process_cover(file_data: bytes, ext: str) -> Tuple[bytes, str]:
    """处理封面图片：缩放到 640x360，返回 (thumbnail_bytes, output_ext)"""
    from io import BytesIO
    ext_lower = ext.lower()
    if ext_lower == ".jpg":
        ext_lower = ".jpeg"
    output_ext = ".webp" if ext_lower in (".webp", ".png") else ".jpeg"

    img = Image.open(BytesIO(file_data))
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img_ratio = img.width / img.height
    target_ratio = COVER_SIZE[0] / COVER_SIZE[1]
    if abs(img_ratio - target_ratio) > 0.01:
        if img_ratio > target_ratio:
            new_w = int(img.height * target_ratio)
            left = (img.width - new_w) // 2
            img = img.crop((left, 0, left + new_w, img.height))
        else:
            new_h = int(img.width / target_ratio)
            top = (img.height - new_h) // 2
            img = img.crop((0, top, img.width, top + new_h))
    img = img.resize(COVER_SIZE, Image.LANCZOS)
    buf = BytesIO()
    fmt = "WEBP" if output_ext == ".webp" else "JPEG"
    img.save(buf, format=fmt, quality=80)
    return buf.getvalue(), output_ext


def _save_cover(file_data: bytes, ext: str, prefix: str) -> Optional[str]:
    """保存封面图片，返回缩略图路径"""
    try:
        thumb, out_ext = _process_cover(file_data, ext)
    except Exception as e:
        logger.error(f"Cover processing failed: {e}")
        raise BusinessException("封面图片处理失败，请检查图片格式")

    covers_dir = settings.storage.covers_dir
    today = date.today()
    dated_dir = covers_dir / str(today.year) / f"{today.month:02d}"
    dated_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{prefix}_{today.strftime('%Y%m%d')}_{datetime.now().strftime('%H%M%S')}{out_ext}"
    path = dated_dir / filename
    path.write_bytes(thumb)
    return str(path)


def download_cover_from_oss(oss_key: str) -> Tuple[bytes, str]:
    """从 OSS 下载封面图片，返回 (file_data, ext)，用完即删"""
    from app.services import oss_service
    import tempfile, os
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".tmp")
    tmp_path = tmp.name
    tmp.close()
    try:
        oss_service.download_to_local(oss_key, tmp_path)
        data = Path(tmp_path).read_bytes()
        ext = Path(oss_key).suffix or ".jpg"
        return data, ext
    finally:
        os.unlink(tmp_path)
        try:
            oss_service.delete_object(oss_key)
        except Exception as e:
            logger.warning(f"Failed to delete OSS cover: {oss_key}, {e}")


# ---------- Library CRUD ----------

def create_library(db: Session, user_no: int, title: str, description: str,
                   is_public: bool, cover_data: Optional[bytes] = None,
                   cover_ext: str = "") -> DocLibrary:
    lib = DocLibrary(
        user_no=user_no, title=title, description=description,
        is_public=is_public,
        review_status=ReviewStatus.APPROVED if not is_public else ReviewStatus.PENDING,
    )
    db.add(lib)
    db.flush()

    if cover_data:
        lib.cover_path = _save_cover(cover_data, cover_ext, f"lib_{lib.id}")

    db.commit()
    db.refresh(lib)

    if is_public:
        _request_ai_review(db, lib)
    return lib


def update_library(db: Session, lib_id: int, user_no: int, **kwargs) -> DocLibrary:
    lib = _get_library(db, lib_id, user_no)
    changed_to_public = False
    for key in ("title", "description", "is_public"):
        if key in kwargs:
            if key == "is_public" and kwargs[key] and not lib.is_public:
                changed_to_public = True
            setattr(lib, key, kwargs[key])
    if "cover_data" in kwargs and kwargs["cover_data"]:
        lib.cover_path = _save_cover(
            kwargs["cover_data"], kwargs.get("cover_ext", ""), f"lib_{lib.id}"
        )
    db.commit()
    db.refresh(lib)

    if changed_to_public:
        _request_ai_review(db, lib)
    return lib


def soft_delete_library(db: Session, lib_id: int, user_no: int) -> DocLibrary:
    lib = _get_library(db, lib_id, user_no)
    lib.is_deleted = True
    db.commit()
    return lib


def get_library_detail(db: Session, lib_id: int, viewer_no: Optional[int] = None) -> dict:
    lib = db.query(DocLibrary).filter(DocLibrary.id == lib_id).first()
    if not lib:
        raise BusinessException("文档库不存在", 404)
    if lib.is_deleted:
        return {"deleted": True, "library_id": lib_id, "title": lib.title, "message": "该文档库已被作者删除"}
    result = lib.to_dict()

    # 权限：仅公开且审核通过，或属于查看者本人
    is_owner = viewer_no and lib.user_no == viewer_no
    if not is_owner and (not lib.is_public or lib.review_status != ReviewStatus.APPROVED):
        if viewer_no is None:
            raise BusinessException("请登录后访问该文档库", 401)
        raise BusinessException("无权访问该文档库", 403)

    return result


def _attach_owner_names(db: Session, items: list) -> list:
    """批量查询文档库列表中每个文档库的创建者显示名"""
    user_nos = list({i.user_no for i in items})
    if not user_nos:
        return [i.to_dict() for i in items]
    users = db.query(SysUser).filter(SysUser.user_no.in_(user_nos)).all()
    name_map = {u.user_no: u.display_name or u.username for u in users}
    result = []
    for i in items:
        d = i.to_dict()
        d["owner_name"] = name_map.get(i.user_no, "")
        result.append(d)
    return result


def list_my_libraries(db: Session, user_no: int, page: int = 1, page_size: int = 20,
                      sort_by: str = "created") -> dict:
    query = db.query(DocLibrary).filter(
        DocLibrary.user_no == user_no,
        DocLibrary.is_deleted == False,
    )
    query = _apply_sort(query, DocLibrary, sort_by)
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": _attach_owner_names(db, items),
    }


def list_shared_libraries(db: Session, page: int = 1, page_size: int = 20,
                          sort_by: str = "created") -> dict:
    query = db.query(DocLibrary).filter(
        DocLibrary.is_public == True,
        DocLibrary.review_status == ReviewStatus.APPROVED,
        DocLibrary.is_deleted == False,
        DocLibrary.doc_count > 0,
    )
    query = _apply_sort(query, DocLibrary, sort_by)
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": _attach_owner_names(db, items),
    }


def pin_library(db: Session, lib_id: int, user_no: int, pinned: bool) -> DocLibrary:
    lib = _get_library(db, lib_id, user_no)
    lib.is_pinned = pinned
    lib.pinned_at = datetime.now() if pinned else None
    db.commit()
    return lib


def update_library_sort(db: Session, lib_id: int, user_no: int, sort_order: int) -> DocLibrary:
    lib = _get_library(db, lib_id, user_no)
    lib.sort_order = sort_order
    db.commit()
    return lib


# ---------- Item CRUD ----------

def add_item(db: Session, library_id: int, user_no: int, task_id: str,
             title_type: str, custom_title: str = "",
             description: str = "", cover_data: Optional[bytes] = None,
             cover_ext: str = "") -> DocItem:
    lib = _get_library(db, library_id, user_no)
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task or task.user_no != user_no:
        raise BusinessException("转写任务不存在或无权访问", 404)
    if task.status != TaskStatus.COMPLETED:
        raise BusinessException("只能添加已完成的转写任务", 400)

    if title_type == "smart":
        title = task.smart_title or task.original_filename
    elif title_type == "original":
        title = task.original_filename
    else:
        title = custom_title.strip()
    if not title:
        raise BusinessException("标题不能为空")

    item = DocItem(
        library_id=library_id, task_id=task_id, user_no=user_no,
        title=title, title_type=TitleType(title_type) if title_type in ("smart","original","custom") else TitleType.SMART,
        description=description,
    )
    db.add(item)
    db.flush()

    if cover_data:
        item.cover_path = _save_cover(cover_data, cover_ext, f"item_{item.id}")

    lib.doc_count = (lib.doc_count or 0) + 1
    db.commit()
    db.refresh(item)
    _sync_meili(item, "add")
    return item


def list_items(db: Session, library_id: int, viewer_no: Optional[int] = None,
               page: int = 1, page_size: int = 50, sort_by: str = "created") -> dict:
    lib = db.query(DocLibrary).filter(DocLibrary.id == library_id).first()
    if not lib:
        raise BusinessException("文档库不存在", 404)
    if lib.is_deleted:
        raise BusinessException("该文档库已被作者删除", 404)

    # 权限：仅公开且审核通过，或属于查看者本人
    is_owner = viewer_no and lib.user_no == viewer_no
    if not is_owner and (not lib.is_public or lib.review_status != ReviewStatus.APPROVED):
        if viewer_no is None:
            raise BusinessException("请登录后访问该文档库", 401)
        raise BusinessException("无权访问该文档库", 403)

    query = db.query(DocItem).filter(DocItem.library_id == library_id)
    query = _apply_sort(query, DocItem, sort_by)
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    # 批量查询关联任务的 asr_model
    from app.models.task import TranscribeTask
    task_ids = [i.task_id for i in items]
    tasks = db.query(TranscribeTask.task_id, TranscribeTask.asr_model).filter(TranscribeTask.task_id.in_(task_ids)).all()
    asr_map = {t.task_id: t.asr_model for t in tasks}

    item_dicts = []
    for i in items:
        d = i.to_dict()
        d["asr_model"] = asr_map.get(i.task_id)
        item_dicts.append(d)

    return {
        "total": total, "page": page, "page_size": page_size,
        "library": lib.to_dict(),
        "items": item_dicts,
    }


def list_reader_items(db: Session, library_id: int, viewer_no: Optional[int] = None,
                      sort_by: str = "title", max_items: int = 500) -> dict:
    """返回连续阅读所需的轻量完整目录。"""
    library = get_library_detail(db, library_id, viewer_no)
    if library.get("deleted"):
        raise BusinessException("该文档库已被作者删除", 404)

    normalized_sort = sort_by if sort_by in ("created", "title", "custom") else "title"
    query = db.query(DocItem).filter(DocItem.library_id == library_id)
    total = query.count()
    if total > max_items:
        raise BusinessException(f"文档数量超过连续阅读上限（{max_items} 篇）", 400)

    items = _apply_sort(query, DocItem, normalized_sort).all()
    return {
        "library": {"id": library["id"], "title": library["title"]},
        "total": total,
        "sort_by": normalized_sort,
        "items": [
            {
                "item_id": item.id,
                "task_id": item.task_id,
                "title": item.title,
                "description": item.description or "",
            }
            for item in items
        ],
    }


def update_item(db: Session, item_id: int, user_no: int, **kwargs) -> DocItem:
    item = _get_item(db, item_id, user_no)
    for key in ("title_type", "description"):
        if key in kwargs and kwargs[key] is not None and kwargs[key] != '':
            if key == "title_type":
                setattr(item, key, TitleType(kwargs[key]))
            else:
                setattr(item, key, kwargs[key])

    # 根据 title_type 解析实际标题
    title_type = kwargs.get("title_type") or item.title_type.value
    if title_type == "custom":
        custom_title = kwargs.get("custom_title", "").strip()
        if custom_title:
            item.title = custom_title
    elif title_type == "smart":
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == item.task_id).first()
        if task:
            item.title = task.smart_title or task.original_filename
    elif title_type == "original":
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == item.task_id).first()
        if task:
            item.title = task.original_filename

    if "cover_data" in kwargs and kwargs["cover_data"]:
        item.cover_path = _save_cover(
            kwargs["cover_data"], kwargs.get("cover_ext", ""), f"item_{item.id}"
        )
    db.commit()
    db.refresh(item)
    _sync_meili(item, "add")
    return item


def delete_item(db: Session, item_id: int, user_no: int) -> dict:
    item = _get_item(db, item_id, user_no)
    lib_id = item.library_id
    _sync_meili(item, "delete")

    # 清理封面文件
    if item.cover_path and os.path.exists(item.cover_path):
        try:
            os.remove(item.cover_path)
        except OSError:
            pass

    db.delete(item)
    lib = db.query(DocLibrary).filter(DocLibrary.id == lib_id).first()
    if lib:
        lib.doc_count = max(0, (lib.doc_count or 1) - 1)
    db.commit()
    return {"deleted": True, "item_id": item_id}


def pin_item(db: Session, item_id: int, user_no: int, pinned: bool) -> DocItem:
    item = _get_item(db, item_id, user_no)
    item.is_pinned = pinned
    item.pinned_at = datetime.now() if pinned else None
    db.commit()
    return item


def update_item_sort(db: Session, item_id: int, user_no: int, sort_order: int) -> DocItem:
    item = _get_item(db, item_id, user_no)
    item.sort_order = sort_order
    db.commit()
    return item


# ---------- Bookmark ----------

def bookmark_library(db: Session, library_id: int, user_no: int) -> DocBookmark:
    lib = db.query(DocLibrary).filter(DocLibrary.id == library_id, DocLibrary.is_deleted == False).first()
    if not lib:
        raise BusinessException("文档库不存在", 404)
    if lib.is_public and lib.review_status == ReviewStatus.APPROVED:
        pass
    elif lib.user_no == user_no:
        pass
    else:
        raise BusinessException("无权收藏该文档库", 403)

    existing = db.query(DocBookmark).filter(
        DocBookmark.user_no == user_no, DocBookmark.library_id == library_id
    ).first()
    if existing:
        raise BusinessException("已收藏过该文档库")

    bm = DocBookmark(user_no=user_no, library_id=library_id)
    db.add(bm)
    db.commit()
    return bm


def remove_bookmark(db: Session, library_id: int, user_no: int):
    db.query(DocBookmark).filter(
        DocBookmark.user_no == user_no, DocBookmark.library_id == library_id
    ).delete()
    db.commit()


def list_bookmarks(db: Session, user_no: int, page: int = 1, page_size: int = 20) -> dict:
    query = db.query(DocBookmark).filter(DocBookmark.user_no == user_no)
    query = query.order_by(DocBookmark.created_at.desc())
    total = query.count()
    bookmarks = query.offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for bm in bookmarks:
        lib = db.query(DocLibrary).filter(DocLibrary.id == bm.library_id).first()
        if lib and not lib.is_deleted:
            items.append({"bookmark_id": bm.id, **lib.to_dict(), "bookmarked_at": bm.created_at.isoformat()})
        else:
            items.append({
                "bookmark_id": bm.id, "library_id": bm.library_id,
                "deleted": True, "title": lib.title if lib else "未知文档库",
                "message": "该文档库已被作者删除",
                "bookmarked_at": bm.created_at.isoformat(),
            })
    return {"total": total, "page": page, "page_size": page_size, "items": items}


# ---------- Review ----------

def _request_ai_review(db: Session, lib: DocLibrary):
    """触发 AI 内容审核，同步等待结果"""
    review = DocReview(
        library_id=lib.id, submitter_no=lib.user_no,
        review_type=ReviewType.AI, status=ReviewStatus.PENDING,
    )
    db.add(review)
    db.commit()

    try:
        from app.config import settings as cfg
        import httpx
        llm_cfg = cfg.llm.get_provider_config()
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {llm_cfg.api_key}",
        }
        payload = {
            "model": llm_cfg.model,
            "messages": [
                {"role": "system", "content": "你是内容审核助手。只返回JSON，不要有任何其他文字。"},
                {"role": "user", "content": (
                    "请审核以下文档库内容是否包含违规信息"
                    "（政治敏感、色情、暴力、违法、广告/垃圾信息）。\n"
                    "返回JSON格式：{\"approved\": true/false, \"reason\": \"不通过原因（通过时为空）\"}\n\n"
                    f"标题：{lib.title}\n描述：{lib.description or '（无）'}"
                )},
            ],
            "temperature": 0.1,
            "max_tokens": 200,
        }
        content = ""
        last_err = None
        for attempt in range(3):
            try:
                with httpx.Client(proxy=None, timeout=30) as client:
                    resp = client.post(
                        f"{llm_cfg.api_base}/chat/completions",
                        json=payload, headers=headers,
                    )
                resp.raise_for_status()
                body = resp.json()
                content = (body["choices"][0]["message"]["content"] or "").strip()
                if content:
                    break
                logger.warning(f"AI review attempt {attempt+1}: empty response")
            except Exception as retry_err:
                last_err = retry_err
                logger.warning(f"AI review attempt {attempt+1} failed: {retry_err}")
        if not content:
            raise ValueError(f"AI审核3次均返回空内容" + (f"，最后错误: {last_err}" if last_err else ""))
        # Strip markdown code fences if present
        if content.startswith("```"):
            content = content.split("\n", 1)[-1].rsplit("```", 1)[0]
        result = json.loads(content)
        approved = result.get("approved", True)
        reason = result.get("reason", "")

        if approved:
            lib.review_status = ReviewStatus.APPROVED
            review.status = ReviewStatus.APPROVED
            review.review_type = ReviewType.AI
        else:
            lib.review_status = ReviewStatus.REJECTED
            lib.review_reason = reason
            review.status = ReviewStatus.REJECTED
            review.reason = reason
            review.review_type = ReviewType.AI
        db.commit()
    except Exception as e:
        logger.error(f"AI review failed for library {lib.id}: {e}")
        # AI 异常则保持 pending，管理员手动处理
        lib.review_status = ReviewStatus.PENDING
        review.status = ReviewStatus.PENDING
        review.reason = f"AI审核异常：{str(e)[:200]}"
        db.commit()


def list_my_reviews(db: Session, user_no: int, page: int = 1, page_size: int = 20) -> dict:
    query = db.query(DocReview).filter(DocReview.submitter_no == user_no)
    query = query.order_by(DocReview.created_at.desc())
    total = query.count()
    reviews = query.offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for r in reviews:
        lib = db.query(DocLibrary).filter(DocLibrary.id == r.library_id).first()
        entry = r.to_dict()
        entry["library_title"] = lib.title if lib else "（已删除）"
        items.append(entry)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def list_pending_reviews(db: Session, page: int = 1, page_size: int = 20) -> dict:
    query = db.query(DocReview).filter(
        DocReview.status != ReviewStatus.APPROVED,
    )
    query = query.order_by(DocReview.created_at.desc())
    total = query.count()
    reviews = query.offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for r in reviews:
        lib = db.query(DocLibrary).filter(DocLibrary.id == r.library_id).first()
        submitter = db.query(SysUser).filter(SysUser.user_no == r.submitter_no).first()
        entry = r.to_dict()
        entry["library_title"] = lib.title if lib else "（已删除）"
        entry["library_description"] = lib.description if lib else ""
        entry["submitter_name"] = submitter.username if submitter else ""
        items.append(entry)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def approve_review(db: Session, review_id: int, reviewer_no: int) -> DocReview:
    review = db.query(DocReview).filter(DocReview.id == review_id).first()
    if not review:
        raise BusinessException("审核记录不存在", 404)
    review.status = ReviewStatus.APPROVED
    review.review_type = ReviewType.MANUAL
    review.reviewer_no = reviewer_no

    lib = db.query(DocLibrary).filter(DocLibrary.id == review.library_id).first()
    if lib:
        lib.review_status = ReviewStatus.APPROVED
        lib.review_reason = None
    db.commit()
    return review


def reject_review(db: Session, review_id: int, reviewer_no: int, reason: str) -> DocReview:
    review = db.query(DocReview).filter(DocReview.id == review_id).first()
    if not review:
        raise BusinessException("审核记录不存在", 404)
    review.status = ReviewStatus.REJECTED
    review.review_type = ReviewType.MANUAL
    review.reviewer_no = reviewer_no
    review.reason = reason

    lib = db.query(DocLibrary).filter(DocLibrary.id == review.library_id).first()
    if lib:
        lib.review_status = ReviewStatus.REJECTED
        lib.review_reason = reason
    db.commit()
    return review


def search_completed_tasks(db: Session, user_no: int, keyword: str = "",
                           date_from: str = "", date_to: str = "",
                           page: int = 1, page_size: int = 20) -> dict:
    query = db.query(TranscribeTask).filter(
        TranscribeTask.user_no == user_no,
        TranscribeTask.status == TaskStatus.COMPLETED,
    )
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(
            (TranscribeTask.smart_title.ilike(like)) |
            (TranscribeTask.original_filename.ilike(like))
        )
    if date_from:
        query = query.filter(TranscribeTask.created_at >= date_from)
    if date_to:
        query = query.filter(TranscribeTask.created_at <= date_to)
    query = query.order_by(TranscribeTask.created_at.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": [
            {
                "task_id": t.task_id,
                "smart_title": t.smart_title,
                "original_filename": t.original_filename,
                "duration": t.duration,
                "asr_model": t.asr_model,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in items
        ],
    }


# ---------- Helpers ----------

def _get_library(db: Session, lib_id: int, user_no: int) -> DocLibrary:
    lib = db.query(DocLibrary).filter(
        DocLibrary.id == lib_id, DocLibrary.is_deleted == False
    ).first()
    if not lib:
        raise BusinessException("文档库不存在", 404)
    if lib.user_no != user_no:
        raise BusinessException("无权操作该文档库", 403)
    return lib


def _get_item(db: Session, item_id: int, user_no: int) -> DocItem:
    item = db.query(DocItem).filter(DocItem.id == item_id).first()
    if not item:
        raise BusinessException("文档不存在", 404)
    lib = db.query(DocLibrary).filter(DocLibrary.id == item.library_id).first()
    if not lib or lib.user_no != user_no:
        raise BusinessException("无权操作该文档", 403)
    return item


def _apply_sort(query, model, sort_by: str):
    query = query.order_by(model.is_pinned.desc())
    query = query.order_by(model.pinned_at.desc())
    if sort_by == "title":
        query = query.order_by(model.title.asc())
    elif sort_by == "doc_count":
        query = query.order_by(model.doc_count.desc())
    elif sort_by == "custom":
        query = query.order_by(model.sort_order.asc(), model.created_at.desc())
    else:
        query = query.order_by(model.created_at.desc())
    return query.order_by(model.id.asc())
