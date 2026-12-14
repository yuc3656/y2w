"""事务内合并索引请求。由单个后台消费者按数据库最新状态重建。"""

import logging
from datetime import datetime, timedelta
from time import monotonic
from typing import Literal
from uuid import uuid4

from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.search_job import SearchJob
from app.services import document_search_service as search

logger = logging.getLogger(__name__)


def enqueue_search(db: Session, kind: Literal["task", "library"], target: str | int) -> None:
    """调用方与业务修改一起提交。新版本可立即重试，保留最早入队时间。"""
    if not settings.search.enabled:
        return
    now = datetime.now()
    values = dict(revision=uuid4().hex, failures=0, ready_at=now)
    row = dict(kind=kind, target=str(target), created_at=now, **values)
    if db.get_bind().dialect.name == "sqlite":
        stmt = sqlite_insert(SearchJob).values(**row).on_conflict_do_update(
            index_elements=["kind", "target"], set_=values,
        )
    else:
        stmt = mysql_insert(SearchJob).values(**row).on_duplicate_key_update(**values)
    db.execute(stmt)


def process_next() -> bool:
    """每次只取一条。进程退出未确认的工作留在表中，重启后可重放。"""
    if not settings.search.enabled:
        return False
    with SessionLocal() as db:
        job = db.query(SearchJob).filter(SearchJob.ready_at <= datetime.now()).order_by(
            SearchJob.ready_at, SearchJob.created_at, SearchJob.kind, SearchJob.target,
        ).first()
        if job is None:
            return False

    waited = max(0, (datetime.now() - job.created_at).total_seconds())
    started = monotonic()
    try:
        with SessionLocal() as db:
            if job.kind == "task":
                ok = search.sync_search_task(db, job.target)
            elif job.kind == "library":
                ok = search.sync_search_library(db, int(job.target))
            else:
                raise ValueError(f"未知索引类型 {job.kind}")
    except Exception:
        logger.exception("索引同步异常 %s/%s", job.kind, job.target)
        ok = False

    with SessionLocal.begin() as db:
        # 网络等待期间可能再次编辑、删除或重新入队。旧确认和旧退避都不能覆盖新请求。
        current = db.query(SearchJob).filter_by(kind=job.kind, target=job.target, revision=job.revision)
        if ok:
            changed = current.delete(synchronize_session=False)
        else:
            delay = min(settings.search.index_retry_max_seconds, 2 ** min(job.failures, 16))
            changed = current.update({
                "failures": job.failures + 1,
                "ready_at": datetime.now() + timedelta(seconds=delay),
            }, synchronize_session=False)
    if not ok and changed:
        logger.warning("索引同步失败 %s/%s，第 %s 次，%s 秒后重试",
                       job.kind, job.target, job.failures + 1, delay)
    logger.info("索引同步 %s/%s ok=%s current=%s wait_ms=%.0f run_ms=%.0f",
                job.kind, job.target, ok, bool(changed),
                waited * 1000, (monotonic() - started) * 1000)
    return True
