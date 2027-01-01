"""离线回归，所有数据库、存储、搜索和模型均隔离。"""

import asyncio
import io
import json
import threading
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from docx import Document
from fastapi import FastAPI, HTTPException, UploadFile
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import get_db
from app.models import DocItem, DocLibrary, SearchJob, SysUser, TaskNote, TaskStatus, TranscribeTask, UserType
from app.models.document import ReviewStatus
from app.routers import auth_router, document_router, task_router
from app.services import asr_service, feedback_service, search_jobs
from app.services import document_search_service as search
from app.tasks.scheduler import _sync_search_jobs


class SearchIOTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.engine = create_engine(f"sqlite:///{self.root / 'fixture.sqlite'}")
        self.addCleanup(self.engine.dispose)
        for model in (SysUser, TranscribeTask, DocLibrary, DocItem, SearchJob):
            model.__table__.create(self.engine)
        with self.engine.begin() as conn:
            conn.exec_driver_sql(f"CREATE TABLE {TaskNote.__tablename__} (id INTEGER PRIMARY KEY, task_id TEXT)")
        self.sessions = sessionmaker(bind=self.engine, autoflush=False)
        self.enterContext(patch.object(settings.storage, "base_path", str(self.root)))
        self.enterContext(patch.multiple(settings.search, enabled=True, hybrid_enabled=False, index_batch_size=10))
        self.enterContext(patch.object(search.embedding_service, "is_enabled", return_value=False))
        self.enterContext(patch.object(search_jobs, "SessionLocal", self.sessions))
        self.enterContext(patch("app.database.SessionLocal", self.sessions))
        self.client = self.enterContext(patch.object(search, "get_search_client")).return_value
        self.index = self.client.index.return_value
        self.index.get_documents.return_value = {"results": [{"id": "obsolete"}]}
        self.index.add_documents.return_value = {"taskUid": 1}
        self.index.delete_documents.return_value = {"taskUid": 2}
        self.client.wait_for_task.return_value = {"status": "succeeded"}
        self.index.search.return_value = {"hits": [{"item_id": 1, "title": "file"}], "totalHits": 1}
        self.source = self.root / "transcript.txt"
        self.source.write_text("短句。", encoding="utf-8")
        self.main_thread = threading.get_ident()
        self.viewer = SimpleNamespace(user_no=1, user_type=UserType.TOP)
        with self.sessions.begin() as db:
            db.add(SysUser(id=1, username="test", user_no=1, user_type=UserType.TOP))
            db.add(TranscribeTask(id=1, task_id="fixture", user_no=1, original_filename="file.wav",
                                  status=TaskStatus.COMPLETED, file_path="", result_path=str(self.root)))
            db.add(DocLibrary(id=1, user_no=1, title="library", is_public=True, review_status=ReviewStatus.APPROVED))
            db.add(DocItem(id=1, user_no=1, title="file", library_id=1, task_id="fixture"))

        def fixture_db():
            with self.sessions() as db:
                yield db

        app = FastAPI()
        app.dependency_overrides.update({
            get_db: fixture_db,
            auth_router.get_current_user_dep: lambda: self.viewer,
            auth_router.get_optional_user_dep: lambda: self.viewer,
        })
        app.include_router(document_router.router)
        app.include_router(task_router.router)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture")
        self.addAsyncCleanup(self.http.aclose)

    def enqueue(self):
        with self.sessions.begin() as db:
            search_jobs.enqueue_search(db, "task", "fixture")

    def job(self):
        with self.sessions() as db:
            return db.query(SearchJob).one_or_none()

    def test_library_privacy_survives_retiring_reviews(self):
        from app.database import _preserve_library_privacy
        from app.services.document_service import get_library_detail, update_library, list_shared_libraries
        from app.services.task_access_service import _has_public_library_access
        from app.exceptions import BusinessException

        with self.sessions.begin() as db:
            library = db.get(DocLibrary, 1)
            library.review_status = ReviewStatus.REJECTED
            library.doc_count = 1
            db.add(DocLibrary(id=2, user_no=1, title="pending", is_public=True,
                              review_status=ReviewStatus.PENDING))
        _preserve_library_privacy(self.engine)
        with self.sessions() as db:
            self.assertFalse(db.get(DocLibrary, 2).is_public)
            self.assertFalse(_has_public_library_access(db, "fixture"))
            self.assertEqual(list_shared_libraries(db)["total"], 0)
            with self.assertRaises(BusinessException):
                get_library_detail(db, 1, 2)
            with self.assertRaises(BusinessException):
                update_library(db, 1, 2, is_public=True)
            with patch("app.services.document_service.enqueue_search"):
                update_library(db, 1, 1, is_public=True)
                _preserve_library_privacy(self.engine)
                db.expire_all()
                self.assertTrue(_has_public_library_access(db, "fixture"))
                self.assertEqual(list_shared_libraries(db)["total"], 1)
                result = get_library_detail(db, 1)
                self.assertTrue(result["is_public"])
                self.assertNotIn("review_status", result)
                self.assertNotIn("review_reason", result)
                update_library(db, 1, 1, is_public=False)
                self.assertFalse(_has_public_library_access(db, "fixture"))
                self.assertFalse(get_library_detail(db, 1, 1)["is_public"])
        self.assertFalse(any("/reviews" in route.path for route in document_router.router.routes))

    async def test_edit_coalesces_and_waits_off_loop(self):
        for name in ("first", "latest"):
            response = await self.http.put("/api/documents/items/1", data={"description": name})
            self.assertEqual(response.status_code, 200)
        self.index.add_documents.assert_not_called()
        self.assertEqual(self.job().target, "fixture")
        seen = []

        def upload(documents):
            seen.append((threading.get_ident(), self.engine.pool.checkedout(), documents[0]["description"]))
            return {"taskUid": 1}

        self.index.add_documents.side_effect = upload
        await _sync_search_jobs()
        self.assertEqual(len(seen), 1)
        self.assertNotEqual(seen[0][0], self.main_thread)
        self.assertEqual(seen[0][1:], (0, "latest"))
        self.assertIsNone(self.job())
        self.assertEqual([call.args[0] for call in self.client.wait_for_task.call_args_list], [1, 2])
        self.index.delete_documents.assert_called_once_with(["obsolete"])

    def test_transaction_rollback_and_disabled_search(self):
        with self.sessions() as db:
            search_jobs.enqueue_search(db, "task", "fixture")
            db.rollback()
        self.assertIsNone(self.job())
        with patch.object(settings.search, "enabled", False):
            self.enqueue()
            self.assertFalse(search_jobs.process_next())
        self.assertIsNone(self.job())

    def test_old_ack_and_failure_do_not_erase_newer_edits(self):
        for successful in (True, False):
            self.enqueue()
            original = self.job()

            def update_again(*args):
                self.enqueue()
                return successful

            with patch.object(search, "sync_search_task", side_effect=update_again):
                self.assertTrue(search_jobs.process_next())
            self.assertNotEqual(self.job().revision, original.revision)
            self.assertEqual(self.job().failures, 0)
            self.assertTrue(search_jobs.process_next())
            self.assertIsNone(self.job())

    def test_failure_retry_and_recovery(self):
        self.enqueue()
        self.client.wait_for_task.return_value = {"status": "failed", "error": {"code": "index_error"}}
        with self.assertLogs(level="WARNING"):
            self.assertTrue(search_jobs.process_next())
        self.index.delete_documents.assert_not_called()
        self.assertEqual(self.job().failures, 1)
        self.assertFalse(search_jobs.process_next())
        self.client.wait_for_task.return_value = {"status": "succeeded"}
        with self.sessions.begin() as db:
            db.query(SearchJob).update({"ready_at": datetime.now()})
        self.assertTrue(search_jobs.process_next())
        self.assertIsNone(self.job())

    def test_canceled_delete_not_treated_as_success(self):
        self.client.wait_for_task.side_effect = [{"status": "succeeded"}, {"status": "canceled"}] * 2
        with self.sessions() as db, self.assertLogs(search.logger, "WARNING"):
            self.assertFalse(search.sync_search_item(db, 1))
            self.assertFalse(search.sync_search_library(db, 1))

    def test_interruption_after_write_replays_stable_ids(self):
        self.enqueue()

        class Interrupted(BaseException):
            pass

        self.client.wait_for_task.side_effect = [{"status": "succeeded"}, Interrupted()]
        with self.assertRaises(Interrupted):
            search_jobs.process_next()
        self.assertIsNotNone(self.job())
        first = self.index.add_documents.call_args.args[0]
        self.client.wait_for_task.side_effect = None
        self.assertTrue(search_jobs.process_next())
        self.assertEqual(first, self.index.add_documents.call_args.args[0])
        self.assertIsNone(self.job())

    def test_failure_on_second_batch_keeps_old_tail_until_replay(self):
        self.source.write_text("多段正文。" * 1800, encoding="utf-8")
        self.enqueue()
        with patch.multiple(settings.search, chunk_size_chars=500, chunk_overlap_chars=0):
            self.client.wait_for_task.side_effect = [{"status": "succeeded"}, {"status": "failed"}]
            with self.assertLogs(level="WARNING"):
                search_jobs.process_next()
            self.assertEqual(self.index.add_documents.call_count, 2)
            self.index.delete_documents.assert_not_called()
            self.assertEqual(self.job().failures, 1)
            self.enqueue()
            self.client.wait_for_task.side_effect = None
            self.assertTrue(search_jobs.process_next())
        self.index.delete_documents.assert_called_once_with(["obsolete"])
        self.assertIsNone(self.job())

    def test_metadata_and_unavailable_embeddings_keep_null_vectors(self):
        with (patch.object(search.embedding_service, "is_enabled", return_value=True),
              patch.object(search.embedding_service, "embed_texts", return_value=None) as embed):
            self.enqueue()
            with self.assertLogs(search.logger, "WARNING"):
                self.assertTrue(search_jobs.process_next())
            self.assertEqual(self.index.add_documents.call_args.args[0][0]["_vectors"], {"default": None})
            self.source.unlink()
            self.enqueue()
            self.assertTrue(search_jobs.process_next())
            doc = self.index.add_documents.call_args.args[0][0]
            self.assertEqual((doc["body_source"], doc["_vectors"]), ("metadata", {"default": None}))
            embed.assert_called_once()

    def test_failed_file_read_preserves_existing_index(self):
        with (self.sessions() as db, self.assertLogs(search.logger, "WARNING"),
              patch.object(Path, "read_text", side_effect=OSError("busy"))):
            self.assertFalse(search.sync_search_task(db, "fixture"))
        self.index.add_documents.assert_not_called()
        self.index.delete_documents.assert_not_called()

    async def test_search_rechecks_visibility_and_preserves_503(self):
        threads = []

        def lookup(*args):
            threads.append(threading.get_ident())
            return {"hits": [{"item_id": 1, "title": "file"}], "totalHits": 1}

        self.index.search.side_effect = lookup
        url = "/api/documents/search?keyword=file"
        self.viewer = None
        self.assertEqual(len((await self.http.get(url)).json()["items"]), 1)
        self.assertNotEqual(threads[0], self.main_thread)
        with self.sessions.begin() as db:
            db.query(DocLibrary).update({"is_public": False})
        self.assertEqual((await self.http.get(url)).json()["items"], [])
        self.index.search.side_effect = TimeoutError
        with self.assertLogs(search.logger, "WARNING"):
            self.assertEqual((await self.http.get(url)).status_code, 503)

    async def test_detail_and_concurrent_docx_exports(self):
        path = "/api/tasks/fixture"
        reads = []
        read = Path.read_text

        def capture(source, *args, **kwargs):
            reads.append(threading.get_ident())
            return read(source, *args, **kwargs)

        with patch.object(Path, "read_text", capture):
            result = (await self.http.get(path)).json()
        self.assertTrue(reads)
        self.assertNotIn(self.main_thread, reads)
        self.assertEqual(result["formatted_transcript"], "短句。")
        with patch.object(task_router, "_generate_docx", wraps=task_router._generate_docx) as generate:
            responses = await asyncio.gather(*(self.http.get(path + "/download/txt") for _ in range(5)))
        generate.assert_called_once()
        for response in responses:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(Document(io.BytesIO(response.content)).paragraphs[-1].text, "短句。")
        self.assertFalse(list(self.root.glob("*.tmp")))

    async def test_summary_skips_text_and_checks_library_visibility(self):
        path = "/api/tasks/fixture?summary_only=true&lib_id=1"
        self.viewer = None
        with patch.object(Path, "read_text", side_effect=AssertionError("正文不应被读取")):
            before = (await self.http.get(path)).json()
            self.assertEqual(before, {
                "task_id": "fixture", "status": "completed",
                "optimization_status": "idle", "optimized_updated_at": None,
            })
            with patch.object(task_router, "_running_optimization_tasks", {"fixture"}):
                running = (await self.http.get(path)).json()
                self.assertEqual(running["optimization_status"], "processing")
            (self.root / "optimized.txt").write_text("新结果", encoding="utf-8")
            done = (await self.http.get(path)).json()
            self.assertTrue(done["optimized_updated_at"])
        full = (await self.http.get("/api/tasks/fixture?lib_id=1")).json()
        self.assertEqual(full["optimized_text"], "新结果")
        self.assertEqual(done["optimized_updated_at"], full["optimized_updated_at"])
        self.assertEqual((await self.http.get(path.replace("lib_id=1", "lib_id=2"))).status_code, 401)
        with self.sessions.begin() as db:
            db.query(DocLibrary).update({"is_public": False})
        self.assertEqual((await self.http.get(path)).status_code, 401)
        self.viewer = SimpleNamespace(user_no=2, user_type=UserType.USER)
        self.assertEqual((await self.http.get(path)).status_code, 403)
        self.assertEqual((await self.http.get("/api/tasks/missing?summary_only=true")).status_code, 404)

    async def test_optimization_refreshes_cache_and_enqueues(self):
        (self.root / "optimized.docx").write_bytes(b"old")
        llm = Mock(optimize_text=AsyncMock(return_value="新版正文"))
        with patch("app.services.llm_service.LLMTextService", return_value=llm):
            resp = await self.http.post("/api/tasks/fixture/retry-optimization")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse((self.root / "optimized.docx").exists())
        self.assertIn("新版正文", (self.root / "transcript.md").read_text(encoding="utf-8"))
        self.assertEqual(self.job().target, "fixture")
        result = await self.http.get("/api/tasks/fixture/download/optimized")
        self.assertEqual(Document(io.BytesIO(result.content)).paragraphs[-1].text, "新版正文")

    async def test_direct_upload_uses_real_stream_and_dispatches_once(self):
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"status": TaskStatus.UPLOADING, "file_size": 6, "result_path": None})
        with patch.object(task_router, "run_transcribe_task", new_callable=AsyncMock) as dispatch:
            response = await self.http.post("/api/tasks/upload/fixture/file", content=b"source")
        self.assertEqual(response.status_code, 200)
        dispatch.assert_awaited_once_with("fixture", 1)
        with self.sessions() as db:
            task = db.query(TranscribeTask).one()
            self.assertEqual(task.status, TaskStatus.PENDING)
            self.assertEqual(Path(task.file_path).read_bytes(), b"source")

    async def test_invalid_second_attachment_cleans_first(self):
        image = io.BytesIO()
        Image.new("RGB", (8, 8)).save(image, format="PNG")
        image.seek(0)
        files = [UploadFile(image, filename="first.png"), UploadFile(io.BytesIO(b"invalid"), filename="second.png")]
        with self.sessions() as db, self.assertRaises(HTTPException):
            await feedback_service.save_attachments(db, files, 1, "fixture")
        self.assertFalse(list(self.root.rglob("*.png")))

    async def test_asr_payload_uses_worker_thread(self):
        engine = object.__new__(asr_service.VolcengineASRService)
        engine._build_headers_submit = Mock(return_value={})
        engine._retry_post = AsyncMock(side_effect=RuntimeError("no network"))
        with patch.object(Path, "read_bytes", side_effect=lambda: b"abc" if threading.get_ident() != self.main_thread else b"bad"):
            with self.assertRaisesRegex(RuntimeError, "no network"):
                await engine.transcribe_local_file(str(self.source))
        self.assertEqual(engine._retry_post.call_args.kwargs["json_data"]["audio"]["data"], "YWJj")

    async def test_asr_json_request_roundtrip(self):
        engine = object.__new__(asr_service.VolcengineASRService)
        payload = {"audio": {"data": "YWJj"}, "request": {"text": "音频"}}
        requests = []

        def respond(req):
            requests.append(req)
            return httpx.Response(200, json={"ok": True})

        transport = httpx.MockTransport(respond)
        client = httpx.AsyncClient(transport=transport, trust_env=False)
        with patch.object(asr_service.httpx, "AsyncClient", return_value=client):
            response = await engine._retry_post("https://fixture.test/asr", json_data=payload, headers={"X-Test": "1"})
        self.assertTrue(response.json()["ok"])
        self.assertEqual(requests[0].method, "POST")
        self.assertEqual(requests[0].headers["X-Test"], "1")
        self.assertEqual(json.loads(requests[0].content), payload)
