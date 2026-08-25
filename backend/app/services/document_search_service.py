"""文档级全文搜索：Meilisearch 分块索引、权限过滤与结果格式化。"""

import hashlib
import logging
import threading
import time
from pathlib import Path
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import DocItem, DocLibrary, ReviewStatus
from app.models.task import TaskStatus, TranscribeTask
from app.models.user import SysUser, UserType

logger = logging.getLogger(__name__)

HIGHLIGHT_START = "\ue000"
HIGHLIGHT_END = "\ue001"

_client = None
_client_failed_at = 0.0
_index_ready = False
_client_lock = threading.Lock()


class SearchUnavailableError(RuntimeError):
    """全文搜索服务不可用。"""


def _task_uid(task_info) -> int:
    uid = getattr(task_info, "task_uid", None)
    if uid is None and isinstance(task_info, dict):
        uid = task_info.get("taskUid")
    if uid is None:
        raise RuntimeError("Meilisearch 未返回任务编号")
    return int(uid)


def _wait_task(client, task_info):
    return client.wait_for_task(
        _task_uid(task_info),
        timeout_in_ms=settings.search.task_timeout_ms,
        interval_in_ms=50,
    )


def _configure_index(client):
    """创建并配置文档分块索引；每个进程只执行一次。"""
    global _index_ready
    if _index_ready:
        return client.index(settings.search.index_name)

    with _client_lock:
        if _index_ready:
            return client.index(settings.search.index_name)

        try:
            client.get_index(settings.search.index_name)
        except Exception:
            task = client.create_index(
                settings.search.index_name,
                {"primaryKey": "id"},
            )
            _wait_task(client, task)

        index = client.index(settings.search.index_name)
        settings_task = index.update_settings({
            "displayedAttributes": [
                "id", "result_key", "result_type", "item_id", "task_id",
                "library_id", "owner_no",
                "is_public", "review_status", "is_deleted", "title",
                "description", "optimized_body", "raw_body", "body_source",
                "created_at", "updated_at",
            ],
            "searchableAttributes": [
                "title", "description", "optimized_body", "raw_body",
            ],
            "filterableAttributes": [
                "result_key", "result_type", "item_id", "task_id",
                "library_id", "owner_no",
                "is_public", "review_status", "is_deleted",
            ],
            "sortableAttributes": ["created_at", "updated_at"],
            "distinctAttribute": "result_key",
        })
        _wait_task(client, settings_task)
        _index_ready = True
        return index


def get_search_client(required: bool = False):
    """获取可用客户端；故障后每 10 秒允许重新连接。"""
    global _client, _client_failed_at, _index_ready
    if not settings.search.enabled:
        if required:
            raise SearchUnavailableError("全文搜索服务未启用")
        return None

    now = time.monotonic()
    if _client is None and now - _client_failed_at < 10:
        if required:
            raise SearchUnavailableError("全文搜索服务暂不可用")
        return None

    try:
        if _client is None:
            import meilisearch
            _client = meilisearch.Client(
                settings.search.url,
                settings.search.api_key or None,
                timeout=settings.search.timeout_seconds,
            )
        _client.health()
        _configure_index(_client)
        return _client
    except Exception as exc:
        logger.warning("Meilisearch connection/configuration failed: %s", exc)
        _client = None
        _index_ready = False
        _client_failed_at = now
        if required:
            raise SearchUnavailableError("全文搜索服务暂不可用") from exc
        return None


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError) as exc:
        logger.warning("Failed to read search source %s: %s", path, exc)
        return ""


def _split_text(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    size = settings.search.chunk_size_chars
    overlap = min(settings.search.chunk_overlap_chars, max(0, size - 1))
    step = max(1, size - overlap)
    return [text[start:start + size] for start in range(0, len(text), step)]


def _load_body_sources(task: TranscribeTask) -> list[tuple[str, str]]:
    if not task.result_path:
        return []
    result_dir = Path(task.result_path)
    optimized = _read_text(result_dir / "optimized.txt")
    raw = _read_text(result_dir / "transcript.txt")
    sources = []
    if optimized:
        sources.append(("optimized", optimized))
    if raw and raw != optimized:
        sources.append(("raw", raw))
    return sources


def _build_documents(item: DocItem, library: DocLibrary, task: TranscribeTask) -> list[dict]:
    created_at = int(item.created_at.timestamp()) if item.created_at else 0
    timestamps = [value for value in (item.updated_at, library.updated_at) if value]
    updated_at = int(max(timestamps).timestamp()) if timestamps else created_at
    base = {
        "result_key": f"item:{item.id}",
        "result_type": "document",
        "item_id": item.id,
        "task_id": item.task_id,
        "library_id": item.library_id,
        "owner_no": library.user_no,
        "is_public": bool(library.is_public),
        "review_status": library.review_status.value if library.review_status else "pending",
        "is_deleted": bool(library.is_deleted),
        "title": item.title,
        "description": item.description or "",
        "created_at": created_at,
        "updated_at": updated_at,
    }

    documents = []
    for source, text in _load_body_sources(task):
        for chunk_no, chunk in enumerate(_split_text(text)):
            document = {
                **base,
                "id": f"{item.id}-{source}-{chunk_no}",
                "optimized_body": chunk if source == "optimized" else "",
                "raw_body": chunk if source == "raw" else "",
                "body_source": source,
            }
            documents.append(document)

    if not documents:
        documents.append({
            **base,
            "id": f"{item.id}-metadata-0",
            "optimized_body": "",
            "raw_body": "",
            "body_source": "metadata",
        })
    return documents


def _build_task_documents(task: TranscribeTask) -> list[dict]:
    """为没有加入任何文档库的已完成转写构建独立搜索结果。"""
    created_at = int(task.created_at.timestamp()) if task.created_at else 0
    updated_at = int(task.updated_at.timestamp()) if task.updated_at else created_at
    task_hash = hashlib.sha1(task.task_id.encode("utf-8")).hexdigest()[:20]
    base = {
        "result_key": f"task:{task.task_id}",
        "result_type": "task",
        "item_id": None,
        "task_id": task.task_id,
        "library_id": None,
        "owner_no": task.user_no,
        "is_public": False,
        "review_status": "private",
        "is_deleted": False,
        "title": task.smart_title or task.original_filename,
        "description": "",
        "created_at": created_at,
        "updated_at": updated_at,
    }

    documents = []
    for source, text in _load_body_sources(task):
        for chunk_no, chunk in enumerate(_split_text(text)):
            documents.append({
                **base,
                "id": f"task-{task_hash}-{source}-{chunk_no}",
                "optimized_body": chunk if source == "optimized" else "",
                "raw_body": chunk if source == "raw" else "",
                "body_source": source,
            })

    if not documents:
        documents.append({
            **base,
            "id": f"task-{task_hash}-metadata-0",
            "optimized_body": "",
            "raw_body": "",
            "body_source": "metadata",
        })
    return documents


def _load_item_context(db: Session, item_id: int):
    return (
        db.query(DocItem, DocLibrary, TranscribeTask)
        .join(DocLibrary, DocLibrary.id == DocItem.library_id)
        .join(TranscribeTask, TranscribeTask.task_id == DocItem.task_id)
        .filter(DocItem.id == item_id)
        .first()
    )


def sync_search_item(db: Session, item_id: int) -> bool:
    """用数据库与结果文件中的最新内容替换一个文档条目的索引。"""
    client = get_search_client()
    if not client:
        return False
    try:
        index = client.index(settings.search.index_name)
        index.delete_documents(filter=f"item_id = {int(item_id)}")
        context = _load_item_context(db, item_id)
        if context:
            item, library, task = context
            index.add_documents(_build_documents(item, library, task))
        return True
    except Exception as exc:
        logger.warning("Failed to sync search item %s: %s", item_id, exc)
        return False


def delete_search_item(item_id: int) -> bool:
    client = get_search_client()
    if not client:
        return False
    try:
        client.index(settings.search.index_name).delete_documents(
            filter=f"item_id = {int(item_id)}"
        )
        return True
    except Exception as exc:
        logger.warning("Failed to delete search item %s: %s", item_id, exc)
        return False


def _filter_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def delete_search_task(task_id: str) -> bool:
    """删除某个转写任务对应的全部文档条目与独立任务索引。"""
    client = get_search_client()
    if not client:
        return False
    try:
        task_info = client.index(settings.search.index_name).delete_documents(
            filter=f"task_id = {_filter_string(task_id)}"
        )
        _wait_task(client, task_info)
        return True
    except Exception as exc:
        logger.warning("Failed to delete search task %s: %s", task_id, exc)
        return False


def sync_search_library(db: Session, library_id: int) -> bool:
    """重建一个文档集的全部条目，用于公开/审核/删除状态变化。"""
    client = get_search_client()
    if not client:
        return False
    try:
        index = client.index(settings.search.index_name)
        index.delete_documents(filter=f"library_id = {int(library_id)}")
        item_ids = [row[0] for row in db.query(DocItem.id).filter(
            DocItem.library_id == library_id
        ).all()]
        batch = []
        for item_id in item_ids:
            context = _load_item_context(db, item_id)
            if not context:
                continue
            batch.extend(_build_documents(*context))
            if len(batch) >= settings.search.index_batch_size:
                index.add_documents(batch)
                batch = []
        if batch:
            index.add_documents(batch)
        return True
    except Exception as exc:
        logger.warning("Failed to sync search library %s: %s", library_id, exc)
        return False


def sync_search_task(db: Session, task_id: str) -> bool:
    """重建任务索引；已归档时只保留文档条目，否则保留独立转写结果。"""
    client = get_search_client()
    if not client:
        return False
    try:
        index = client.index(settings.search.index_name)
        _wait_task(
            client,
            index.delete_documents(filter=f"task_id = {_filter_string(task_id)}"),
        )

        contexts = (
            db.query(DocItem, DocLibrary, TranscribeTask)
            .join(DocLibrary, DocLibrary.id == DocItem.library_id)
            .join(TranscribeTask, TranscribeTask.task_id == DocItem.task_id)
            .filter(DocItem.task_id == task_id)
            .all()
        )
        documents = []
        if contexts:
            for context in contexts:
                documents.extend(_build_documents(*context))
        else:
            task = db.query(TranscribeTask).filter(
                TranscribeTask.task_id == task_id,
                TranscribeTask.status == TaskStatus.COMPLETED,
            ).first()
            if task:
                documents = _build_task_documents(task)

        for start in range(0, len(documents), settings.search.index_batch_size):
            _wait_task(
                client,
                index.add_documents(documents[start:start + settings.search.index_batch_size]),
            )
        return True
    except Exception as exc:
        logger.warning("Failed to sync search task %s: %s", task_id, exc)
        return False


def rebuild_document_search_index(db: Session) -> dict:
    """清空并全量重建索引，适用于首次上线和故障修复。"""
    client = get_search_client(required=True)
    index = client.index(settings.search.index_name)
    _wait_task(client, index.delete_all_documents())

    item_ids = [row[0] for row in db.query(DocItem.id).order_by(DocItem.id.asc()).all()]
    batch = []
    document_count = 0
    indexed_items = 0
    indexed_tasks = 0
    for item_id in item_ids:
        context = _load_item_context(db, item_id)
        if not context:
            continue
        documents = _build_documents(*context)
        batch.extend(documents)
        document_count += len(documents)
        indexed_items += 1
        if len(batch) >= settings.search.index_batch_size:
            _wait_task(client, index.add_documents(batch))
            batch = []

    archived_task_exists = db.query(DocItem.id).filter(
        DocItem.task_id == TranscribeTask.task_id
    ).exists()
    task_ids = [row[0] for row in db.query(TranscribeTask.task_id).filter(
        TranscribeTask.status == TaskStatus.COMPLETED,
        ~archived_task_exists,
    ).order_by(TranscribeTask.id.asc()).all()]
    for task_id in task_ids:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if not task:
            continue
        documents = _build_task_documents(task)
        batch.extend(documents)
        document_count += len(documents)
        indexed_tasks += 1
        if len(batch) >= settings.search.index_batch_size:
            _wait_task(client, index.add_documents(batch))
            batch = []
    if batch:
        _wait_task(client, index.add_documents(batch))

    return {
        "indexed_items": indexed_items,
        "indexed_tasks": indexed_tasks,
        "indexed_chunks": document_count,
        "index_name": settings.search.index_name,
    }


def _highlight_segments(value: str) -> list[dict]:
    """把 Meilisearch 标记转换为安全的文本片段，前端无需 v-html。"""
    value = value or ""
    segments = []
    cursor = 0
    while cursor < len(value):
        start = value.find(HIGHLIGHT_START, cursor)
        if start < 0:
            segments.append({"text": value[cursor:], "matched": False})
            break
        if start > cursor:
            segments.append({"text": value[cursor:start], "matched": False})
        end = value.find(HIGHLIGHT_END, start + len(HIGHLIGHT_START))
        if end < 0:
            segments.append({"text": value[start + len(HIGHLIGHT_START):], "matched": False})
            break
        segments.append({
            "text": value[start + len(HIGHLIGHT_START):end],
            "matched": True,
        })
        cursor = end + len(HIGHLIGHT_END)
    if not segments and value:
        segments.append({"text": value, "matched": False})
    return segments


def _has_highlight(value: str) -> bool:
    return HIGHLIGHT_START in (value or "")


def _format_match(hit: dict, title: str, description: str) -> dict:
    formatted = hit.get("_formatted", {})
    title_value = formatted.get("title") or title
    description_value = formatted.get("description") or description or ""
    optimized_value = formatted.get("optimized_body") or ""
    raw_value = formatted.get("raw_body") or ""
    if _has_highlight(optimized_value):
        snippet_value = optimized_value
        snippet_source = "optimized"
    elif _has_highlight(raw_value):
        snippet_value = raw_value
        snippet_source = "raw"
    elif optimized_value:
        snippet_value = optimized_value
        snippet_source = "optimized"
    else:
        snippet_value = raw_value
        snippet_source = "raw" if raw_value else ""

    matched_fields = []
    if _has_highlight(title_value):
        matched_fields.append("title")
    if _has_highlight(description_value):
        matched_fields.append("description")
    if _has_highlight(optimized_value) or _has_highlight(raw_value):
        matched_fields.append("body")

    return {
        "matched_fields": matched_fields,
        "snippet_source": snippet_source,
        "title_segments": _highlight_segments(title_value),
        "description_segments": _highlight_segments(description_value),
        "snippet_segments": _highlight_segments(snippet_value),
    }


def search_documents(
    db: Session,
    keyword: str,
    viewer: Optional[SysUser] = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    keyword = keyword.strip()
    if not keyword:
        return {"query": "", "total": 0, "page": page, "page_size": page_size, "items": []}

    client = get_search_client(required=True)
    index = client.index(settings.search.index_name)
    viewer_no = viewer.user_no if viewer else None
    is_staff = bool(viewer and viewer.user_type in (UserType.ADMIN, UserType.TOP))
    public_filter = (
        "is_public = true AND review_status = 'approved' AND is_deleted = false"
    )
    if is_staff:
        access_filter = "is_deleted = false"
    elif viewer_no is not None:
        access_filter = (
            f"({public_filter}) OR (owner_no = {int(viewer_no)} AND is_deleted = false)"
        )
    else:
        access_filter = public_filter

    try:
        search_result = index.search(keyword, {
            "page": page,
            "hitsPerPage": page_size,
            "distinct": "result_key",
            "filter": access_filter,
            "matchingStrategy": "all",
            "attributesToRetrieve": [
                "result_key", "result_type", "item_id", "task_id", "library_id",
                "title", "description", "optimized_body", "raw_body", "body_source",
            ],
            "attributesToHighlight": [
                "title", "description", "optimized_body", "raw_body",
            ],
            "attributesToCrop": ["optimized_body:45", "raw_body:45"],
            "cropMarker": "…",
            "highlightPreTag": HIGHLIGHT_START,
            "highlightPostTag": HIGHLIGHT_END,
        })
    except Exception as exc:
        logger.warning("Document search failed: %s", exc)
        raise SearchUnavailableError("全文搜索服务暂不可用") from exc

    hits = search_result.get("hits", [])
    item_ids = [
        int(hit["item_id"])
        for hit in hits
        if hit.get("result_type", "document") == "document" and hit.get("item_id") is not None
    ]
    task_ids = [
        str(hit["task_id"])
        for hit in hits
        if hit.get("result_type") == "task" and hit.get("task_id")
    ]

    public_condition = and_(
        DocLibrary.is_public.is_(True),
        DocLibrary.review_status == ReviewStatus.APPROVED,
        DocLibrary.is_deleted.is_(False),
    )
    if is_staff:
        allowed_condition = DocLibrary.is_deleted.is_(False)
    elif viewer_no is not None:
        allowed_condition = or_(
            public_condition,
            and_(DocLibrary.user_no == viewer_no, DocLibrary.is_deleted.is_(False)),
        )
    else:
        allowed_condition = public_condition

    rows = []
    if item_ids:
        rows = (
            db.query(DocItem, DocLibrary, SysUser)
            .join(DocLibrary, DocLibrary.id == DocItem.library_id)
            .outerjoin(SysUser, SysUser.user_no == DocLibrary.user_no)
            .filter(DocItem.id.in_(item_ids), allowed_condition)
            .all()
        )
    row_map = {row[0].id: row for row in rows}

    task_rows = []
    if task_ids and viewer_no is not None:
        archived_task_exists = db.query(DocItem.id).filter(
            DocItem.task_id == TranscribeTask.task_id
        ).exists()
        task_query = (
            db.query(TranscribeTask, SysUser)
            .outerjoin(SysUser, SysUser.user_no == TranscribeTask.user_no)
            .filter(
                TranscribeTask.task_id.in_(task_ids),
                TranscribeTask.status == TaskStatus.COMPLETED,
                ~archived_task_exists,
            )
        )
        if not is_staff:
            task_query = task_query.filter(TranscribeTask.user_no == viewer_no)
        task_rows = task_query.all()
    task_row_map = {row[0].task_id: row for row in task_rows}

    items = []
    for hit in hits:
        result_type = hit.get("result_type", "document")
        if result_type == "task":
            task_id = str(hit.get("task_id") or "")
            row = task_row_map.get(task_id)
            if not row:
                continue
            task, owner = row
            title = task.smart_title or task.original_filename
            items.append({
                "result_key": f"task:{task.task_id}",
                "result_type": "task",
                "item_id": None,
                "task_id": task.task_id,
                "library_id": None,
                "title": title,
                "description": "",
                "cover_path": None,
                "library_title": "",
                "owner_name": (owner.display_name or owner.username) if owner else "",
                "is_mine": task.user_no == viewer_no,
                "is_public": False,
                **_format_match(hit, title, ""),
            })
            continue

        item_id = int(hit["item_id"])
        row = row_map.get(item_id)
        if not row:
            continue
        item, library, owner = row
        item_dict = item.to_dict()
        items.append({
            "result_key": f"item:{item.id}",
            "result_type": "document",
            "item_id": item.id,
            "task_id": item.task_id,
            "library_id": library.id,
            "title": item.title,
            "description": item.description or "",
            "cover_path": item_dict.get("cover_path"),
            "library_title": library.title,
            "owner_name": (owner.display_name or owner.username) if owner else "",
            "is_mine": viewer_no is not None and library.user_no == viewer_no,
            "is_public": bool(
                library.is_public and library.review_status == ReviewStatus.APPROVED
            ),
            **_format_match(hit, item.title, item.description or ""),
        })

    total = search_result.get("totalHits", search_result.get("estimatedTotalHits", len(items)))
    if page == 1 and not items:
        total = 0
    return {
        "query": keyword,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }
