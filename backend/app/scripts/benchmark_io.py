"""在隔离 ASGI 应用测量阻塞。运行 python -m app.scripts.benchmark_io。"""

import asyncio
import json
import math
import time
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import get_db
from app.models import Base, DocItem, DocLibrary, SearchJob, TaskNote, TaskStatus, TranscribeTask, UserType
from app.routers import auth_router, document_router, task_router
from app.services import document_search_service as search
from app.services import search_jobs

DELAY = 0.1
CONCURRENCY = 4
ROUNDS = 5
TICK = 0.01


class DelayedIndex:
    writes = 0

    def index(self, name):
        return self

    def search(self, query, params):
        time.sleep(DELAY)
        return {"hits": [], "totalHits": 0}

    def get_documents(self, params):
        return {"results": []}

    def delete_documents(self, *args, **kwargs):
        return {"taskUid": 1}

    def add_documents(self, docs):
        time.sleep(DELAY)
        self.writes += 1
        return {"taskUid": 2}

    def wait_for_task(self, *args, **kwargs):
        return {"status": "succeeded"}


async def measure(call):
    """每轮一个心跳探针，测量该轮最大超时，避免长时间阻塞反而减少样本。"""
    latencies, stalls, elapsed = [], [], []
    for _ in range(ROUNDS):
        start = time.perf_counter()
        samples = []

        async def probe():
            last = time.perf_counter()
            while True:
                await asyncio.sleep(TICK)
                now = time.perf_counter()
                samples.append(max(0, now - last - TICK))
                last = now

        async def request(i):
            begin = time.perf_counter()
            response = await call(i)
            response.raise_for_status()
            latencies.append(time.perf_counter() - begin)

        monitor = asyncio.create_task(probe())
        try:
            await asyncio.gather(*(request(i) for i in range(CONCURRENCY)))
            elapsed.append(time.perf_counter() - start)
            await asyncio.sleep(2 * TICK)
            stalls.append(max(samples))
        finally:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
    return {
        "request_p95_ms": round(sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1] * 1000, 1),
        "batch_median_ms": round(median(elapsed) * 1000, 1),
        "peak_lag_median_ms": round(median(stalls) * 1000, 1),
    }


async def measure_poll_bytes(client, root):
    """在同一任务上比较完整详情和重新生成期间的状态响应，不含 HTTP 头和压缩。"""
    (root / "transcript.txt").write_text("这是模拟转写正文。" * 10000, encoding="utf-8")
    (root / "optimized.txt").write_text("这是模拟优化结果。" * 10000, encoding="utf-8")
    (root / "transcript_formatted.txt").unlink()  # 模拟尚未生成排版文件的旧任务
    segments = [{"text": "一个时间片。", "start_time": i, "end_time": i + 1} for i in range(1000)]
    (root / "utterances.json").write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")
    with patch.object(task_router, "_running_optimization_tasks", {"fixture0"}):
        full = await client.get("/api/tasks/fixture0")
        summary = await client.get("/api/tasks/fixture0?summary_only=true")
    full.raise_for_status()
    summary.raise_for_status()
    assert full.json()["optimization_status"] == summary.json()["optimization_status"] == "processing"
    return {"full": len(full.content), "summary": len(summary.content)}


async def main():
    with ExitStack() as stack:
        root = Path(stack.enter_context(TemporaryDirectory()))
        engine = create_engine(f"sqlite:///{root / 'test.db'}")
        stack.callback(engine.dispose)
        # 只需查询笔记 ID，使用与 SQLite 兼容的最小表。
        with engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {TaskNote.__tablename__} (id INTEGER PRIMARY KEY, task_id TEXT)")
        tables = [DocItem.__table__, DocLibrary.__table__, TranscribeTask.__table__, SearchJob.__table__]
        Base.metadata.create_all(engine, tables=tables)
        sessions = sessionmaker(bind=engine, autoflush=False)
        stack.enter_context(patch.object(search_jobs, "SessionLocal", sessions))
        stack.enter_context(patch.multiple(settings.search, enabled=True, hybrid_enabled=False))
        stack.enter_context(patch.object(search.embedding_service, "is_enabled", return_value=False))
        index = DelayedIndex()
        stack.enter_context(patch.object(search, "get_search_client", return_value=index))
        with sessions.begin() as db:
            db.add(DocLibrary(id=1, user_no=1, title="fixture"))
            for i in range(CONCURRENCY):
                db.add(TranscribeTask(id=i+1, task_id=f"fixture{i}", user_no=1, original_filename="a.wav",
                                      file_path="", status=TaskStatus.COMPLETED, result_path=str(root)))
                db.add(DocItem(id=i+1, title="test", task_id=f"fixture{i}", user_no=1, library_id=1))
        (root / "transcript.txt").write_text("基准。" * 1000, encoding="utf-8")
        (root / "transcript_formatted.txt").write_text("基准。" * 1000, encoding="utf-8")

        def fixture_db():
            with sessions() as db:
                yield db

        def viewer():
            return SimpleNamespace(user_no=1, user_type=UserType.TOP)

        app = FastAPI()
        app.dependency_overrides.update({get_db: fixture_db, auth_router.get_current_user_dep: viewer,
                                         auth_router.get_optional_user_dep: viewer})
        app.include_router(document_router.router)
        app.include_router(task_router.router)
        original_read = Path.read_text

        def delayed_read(path, *args, **kwargs):
            if path == root / "transcript.txt":
                time.sleep(DELAY)
            return original_read(path, *args, **kwargs)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
            await client.get("/api/tasks/fixture0")
            results = {}
            results["search"] = await measure(lambda i: client.get("/api/documents/search?keyword=test"))
            with patch.object(Path, "read_text", delayed_read):
                results["read"] = await measure(lambda i: client.get(f"/api/tasks/fixture{i}"))
            results["edit"] = await measure(
                lambda i: client.put(f"/api/documents/items/{i+1}", data={"description": "new"})
            )
            results["writes_before_drain"] = index.writes
            started = time.perf_counter()
            while await asyncio.to_thread(search_jobs.process_next):
                if time.perf_counter() - started > 10:
                    raise TimeoutError("索引队列未清空")
            results["drain_ms"] = round((time.perf_counter() - started) * 1000, 1)
            results["index_writes"] = index.writes
            with sessions() as db:
                assert db.query(SearchJob).count() == 0 and index.writes == CONCURRENCY
            results["poll_bytes"] = await measure_poll_bytes(client, root)
            print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
