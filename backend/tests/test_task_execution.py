"""任务轮次、文件和结算回归。只访问临时目录及独立 SQLite。"""

import asyncio
import shutil
import threading
import unittest
import wave
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import BigInteger, create_engine, text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import ensure_task_execution_schema
from app.exceptions import BusinessException
from app.models import Base, SearchJob, SysUser, TaskQuota, TaskStatus, TranscribeTask, UserQuota, UserType
from app.models.task import TaskType
from app.routers import task_router
from app.services import document_search_service, quota_service, search_jobs, task_execution, task_service
from app.services.agent import agent_tools
from app.services.asr_service import ASRResult, BaseASRService
from app.services.task_execution import Attempt, AttemptStopped
from app.tasks import failure_alert_task, stale_cleanup_task


@compiles(BigInteger, "sqlite")
def sqlite_integer(*args, **kwargs):
    return "INTEGER"


@compiles(MEDIUMTEXT, "sqlite")
def sqlite_text(*args, **kwargs):
    return "TEXT"


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        engine = create_engine(f"sqlite:///{tmp / 'execution.sqlite'}")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        ensure_task_execution_schema(engine)
        self.sessions = sessionmaker(bind=engine, autoflush=False)
        for module in (task_execution, search_jobs, stale_cleanup_task):
            self.enterContext(patch.object(module, "SessionLocal", self.sessions))
        self.enterContext(patch.object(settings.storage, "base_path", str(tmp)))
        self.enterContext(patch.object(task_service, "_task_semaphore", asyncio.BoundedSemaphore(1)))
        self.enterContext(patch.object(settings.search, "enabled", True))
        self.sync = self.enterContext(patch.object(document_search_service, "sync_search_task", return_value=True))
        self.asr = self.enterContext(patch.object(task_service, "get_asr_service")).return_value
        self.asr.transcribe_local_file = AsyncMock(return_value=ASRResult("原文"))
        self.llm = self.enterContext(patch.object(task_service, "LLMTextService")).return_value
        self.llm.generate_title = AsyncMock(return_value="标题")
        self.llm.optimize_text = AsyncMock(return_value="优化")
        self.source = tmp / "source.wav"
        with wave.open(str(self.source), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(32000))
        self.user = SimpleNamespace(user_no=1, user_type=UserType.USER)
        now = datetime.now()
        with self.sessions.begin() as db:
            db.add(SysUser(user_no=1, username="fixture", user_type=UserType.USER,
                           phone="123", phone_verified=True))
            db.add(UserQuota(user_no=1, monthly_limit_seconds=100, period_year=now.year,
                             period_month=now.month, limit_manually_set=True))

    async def start_parts(self):
        from app.services import oss_service
        from oss2.models import PartInfo

        self.enterContext(patch.object(task_router, "_enforce_task_limits"))
        self.budget = self.enterContext(patch.object(oss_service, "budget_allows", return_value=True))
        self.enterContext(patch.object(settings.oss, "enabled", True))
        self.enterContext(patch.object(settings.oss, "access_key_id", "fixture"))
        self.enterContext(patch.object(settings.oss, "access_key_secret", "fixture"))
        self.enterContext(patch.object(settings.storage, "upload_chunk_size_mb", 1))
        self.bucket = self.enterContext(patch.object(oss_service, "_get_bucket")).return_value
        self.bucket.init_multipart_upload.return_value.upload_id = "parts"
        self.parts = [PartInfo(2, 'B'*32, size=1), PartInfo(1, 'A'*32, size=1048576)]
        self.bucket.list_parts.side_effect = lambda *args, **kwargs: SimpleNamespace(
            parts=list(self.parts),
            is_truncated=False, next_marker="",
        )
        self.bucket.head_object.return_value.content_length = 1048577
        self.bucket.sign_url.return_value = "https://oss.invalid/part"
        with self.sessions() as db:
            init = await task_router.upload_init(filename="sample.wav", file_size=1048577,
                asr_model="doubao_v2", use_oss=True, multipart=True, user=self.user, db=db)
        self.assertTrue(init["oss_multipart"])
        return init["task_id"]

    async def test_resume_parts_only_for_owner_and_complete_once(self):
        task_id = await self.start_parts()
        with self.sessions() as db:
            other = SimpleNamespace(user_no=2, user_type=UserType.USER)
            with self.assertRaises(HTTPException):
                task_router.sign_oss_parts(task_id, 1, other, db)
            self.bucket.sign_url.assert_not_called()
            with self.assertRaises(HTTPException):
                task_router.sign_oss_parts(task_id, 3, self.user, db)
            self.assertEqual(len(task_router.sign_oss_parts(task_id, 1, self.user, db)["urls"]), 2)
            self.assertEqual(self.bucket.sign_url.call_args.kwargs["params"], {"partNumber": "2", "uploadId": "parts"})
            self.assertNotIn("oss_upload_id", self.task(task_id).to_dict())
            resume = await task_router.resume_oss(task_id, self.user, db)
            self.assertEqual(resume["parts"], {1:"a"*32, 2:"b"*32})
            jobs = BackgroundTasks()
            for _ in range(2):
                await task_router.complete_oss(task_id, jobs, self.user, db)
            self.assertEqual(len(jobs.tasks), 1)
            self.bucket.complete_multipart_upload.assert_called_once()
            self.assertEqual(self.task(task_id).status, TaskStatus.PENDING)

    async def test_budget_switch_keeps_task_and_blocks_new_signatures(self):
        task_id = await self.start_parts()
        self.budget.return_value = False
        with self.sessions() as db:
            self.assertTrue(task_router.sign_oss_parts(task_id, 1, self.user, db)["local_fallback"])
            self.assertTrue((await task_router.resume_oss(task_id, self.user, db))["local_fallback"])
            self.assertTrue((await task_router.complete_oss(task_id, BackgroundTasks(), self.user, db))["local_fallback"])
            self.bucket.sign_url.assert_not_called()
            self.bucket.complete_multipart_upload.assert_not_called()
            with self.assertRaises(HTTPException):
                task_router.switch_to_local(task_id, SimpleNamespace(user_no=2), db)
            with patch.object(task_router, "cleanup_oss_file"):
                local = task_router.switch_to_local(task_id, self.user, db)
            self.assertEqual(local["chunk_size"], 1048576)
            self.bucket.abort_multipart_upload.assert_called_once()
            task = self.task(task_id)
            self.assertFalse(task.use_oss)
            self.assertIsNone(task.oss_key)
            self.assertEqual(task.status, TaskStatus.UPLOADING)
            init = await task_router.upload_init(filename="another.wav", file_size=1048577,
                asr_model="doubao_v2", use_oss=True, multipart=True, user=self.user, db=db)
            self.assertTrue(init["local_fallback"])
            self.assertFalse(self.task(init["task_id"]).use_oss)
            self.bucket.init_multipart_upload.assert_called_once()

    def test_coordinator_unavailable_defaults_to_local(self):
        from app.services import oss_service

        with patch.object(oss_service, "_get_server_port", return_value=8001), patch.object(
            oss_service, "HTTPConnection"
        ) as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"allowed":"true"}'
            self.assertFalse(oss_service.budget_allows(10))
            connection.assert_called_with("127.0.0.1", 5001, timeout=5)
            response.read.return_value = b'{"allowed":true}'
            self.assertTrue(oss_service.budget_allows(10))
            connection.return_value.getresponse.side_effect = TimeoutError
            self.assertFalse(oss_service.budget_allows())

    async def test_bad_parts_never_queue_and_cancel_aborts(self):
        task_id = await self.start_parts()
        jobs = BackgroundTasks()
        with self.sessions() as db:
            self.parts.pop()
            with self.assertRaises(HTTPException):
                await task_router.complete_oss(task_id, jobs, self.user, db)
            self.bucket.complete_multipart_upload.assert_not_called()
            self.assertFalse(jobs.tasks)
            self.assertEqual(self.task(task_id).status, TaskStatus.UPLOADING)
            await task_router.cancel_task(task_id, self.user, db)
            self.bucket.abort_multipart_upload.assert_called_once_with(self.task(task_id).oss_key, "parts")
            with self.assertRaises(HTTPException):
                task_router.sign_oss_parts(task_id, 1, self.user, db)

    async def test_timeout_aborts_oss_and_rejects_late_completion(self):
        task_id = await self.start_parts()
        with self.sessions.begin() as db:
            db.query(TranscribeTask).filter_by(task_id=task_id).update({"updated_at":datetime.now()-timedelta(days=1)})
        await stale_cleanup_task.cleanup_stale_tasks()
        self.bucket.abort_multipart_upload.assert_called_once()
        with self.sessions() as db, self.assertRaises(HTTPException):
            await task_router.complete_oss(task_id, BackgroundTasks(), self.user, db)

    async def test_oss_migration_replays(self):
        from app.migrations import v004_oss_upload
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE transcribe_task (id INTEGER PRIMARY KEY)")
            conn.exec_driver_sql("INSERT INTO transcribe_task VALUES(1)")
            for _ in range(2):
                v004_oss_upload.upgrade(conn)
                v004_oss_upload.validate(conn)
            self.assertEqual(conn.exec_driver_sql("SELECT * FROM transcribe_task").one(), (1, None, None))

    def make_task(self, status=TaskStatus.PROCESSING, model="doubao_v2", task_id="test"):
        with self.sessions.begin() as db:
            db.add(TranscribeTask(task_id=task_id, user_no=1, original_filename="sample.wav",
                                  file_path=str(self.source), status=status, asr_model=model, file_size=4))
        return Attempt(task_id, 1)

    def task(self, task_id="test"):
        with self.sessions() as db:
            return db.query(TranscribeTask).filter_by(task_id=task_id).one()

    def quota(self):
        with self.sessions() as db:
            info = quota_service.get_quota_info(db, 1)
            return info["used_seconds"], info["reserved_seconds"], info["remaining_seconds"]

    def fake_audio(self, duration=20):
        async def extract(source, dest):
            Path(dest).write_bytes(b"wav")

        self.enterContext(patch.object(task_service, "extract_audio", extract))
        self.enterContext(patch.object(task_service, "get_media_duration", return_value=duration))

    def test_incompatible_schema_is_not_rewritten(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE transcribe_task (attempt_no TEXT)"))
            conn.execute(text("INSERT INTO transcribe_task VALUES ('old')"))
        with self.assertRaises(RuntimeError):
            ensure_task_execution_schema(engine)
        with engine.connect() as conn:
            self.assertEqual(conn.scalar(text("SELECT attempt_no FROM transcribe_task")), "old")

    def test_rounding_and_duplicate_settlement(self):
        attempt = self.make_task()
        for duration in (100.1, 0, -1, float("nan"), float("inf")):
            with self.assertRaises(BusinessException):
                attempt.reserve(duration)
        self.assertEqual(self.quota(), (0, 0, 100))
        self.assertEqual(quota_service.billable_seconds(10.1, "sensevoice"), 2)
        self.assertEqual(quota_service.billable_seconds(0.01, "sensevoice"), 1)
        attempt.reserve(59.1)
        attempt.reserve(59.1)
        self.assertEqual(self.quota(), (0, 60, 40))
        attempt.complete("audio", "result")
        with self.assertRaises(AttemptStopped):
            attempt.complete("duplicate", "duplicate")
        self.assertFalse(attempt.abort(TaskStatus.PROCESSING, "late"))
        self.assertEqual(self.quota(), (60, 0, 40))
        self.assertEqual(self.task().result_path, "result")

    def test_rollover_only_settles_original_month(self):
        attempt = self.make_task()
        attempt.reserve(40)
        original = datetime.now()
        next_month = original.replace(day=1) + timedelta(days=32)
        with patch.object(quota_service, "datetime") as clock:
            clock.now.return_value = next_month
            self.assertEqual(self.quota()[:2], (0, 0))
            attempt.complete("audio", "result")
            self.assertEqual(self.quota()[:2], (0, 0))
        with self.sessions() as db:
            entry = db.query(TaskQuota).one()
            self.assertEqual((entry.period, entry.state, entry.seconds),
                             (original.year * 100 + original.month, "settled", 40))

    def test_rollback_and_crash_recovery(self):
        attempt = self.make_task()
        attempt.reserve(40)
        with patch.object(task_execution, "settle_quota", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                attempt.complete("audio", "result")
        self.assertEqual(self.task().status, TaskStatus.PROCESSING)
        self.assertIsNone(self.task().result_path)
        self.assertEqual(self.quota(), (0, 40, 60))
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"updated_at": datetime.now() - timedelta(hours=1)})
        stale_cleanup_task.cleanup_stale_tasks_on_startup()
        stale_cleanup_task.cleanup_stale_tasks_on_startup()
        self.assertEqual(self.task().status, TaskStatus.FAILED)
        self.assertEqual(self.quota(), (0, 0, 100))
        with self.sessions() as db:
            self.assertEqual(db.query(TaskQuota).one().state, "released")

    def test_stale_candidate_loses_to_heartbeat_and_retry(self):
        attempt = self.make_task()
        now = datetime.now()
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"updated_at": now - timedelta(hours=1)})
        candidate = self.task()
        self.assertTrue(attempt.touch(TaskStatus.PROCESSING))
        self.assertFalse(stale_cleanup_task._expire(candidate, now, False))
        attempt.abort(TaskStatus.PROCESSING, "old")
        failed = self.task()
        with self.sessions() as db:
            number = task_service.reset_task_for_retry(db, failed)
        new = Attempt("test", number)
        self.assertTrue(new.queue())
        new.start()
        self.assertFalse(stale_cleanup_task._expire(candidate, now + timedelta(hours=1), False))
        self.assertTrue(new.abort(TaskStatus.PROCESSING, "new"))
        with self.sessions.begin() as db:
            failure_alert_task._mark_alerted(db, failed)
        self.assertFalse(self.task().alerted)
        self.assertEqual(self.task().error_message, "new")

    async def test_late_asr_after_cancel_and_retry(self):
        self.fake_audio()
        old = self.make_task(TaskStatus.PENDING)

        async def late_result(path):
            with self.sessions() as db:
                await task_router.cancel_task("test", self.user, db)
                number = task_service.reset_task_for_retry(db, self.task())
            self.assertEqual(number, 2)
            new = Attempt("test", number)
            self.assertTrue(new.queue())
            new.start()
            new.reserve(77)
            return ASRResult("迟到的结果")

        self.asr.transcribe_local_file.side_effect = late_result
        await task_service._execute_transcribe_task(old)
        self.asr.transcribe_local_file.assert_awaited_once()
        self.llm.generate_title.assert_not_called()
        self.llm.optimize_text.assert_not_called()
        self.assertFalse(old.abort(TaskStatus.PROCESSING, "late failure"))
        with self.assertRaises(AttemptStopped):
            old.complete("old", "old")
        current = self.task()
        self.assertEqual((current.attempt_no, current.status, current.duration), (2, TaskStatus.PROCESSING, 77))
        self.assertIsNone(current.result_path)
        self.assertEqual(self.quota(), (0, 77, 23))
        self.assertFalse(list(settings.storage.audio_dir.rglob("audio.wav")))

    async def test_cancel_while_queued_releases_slot(self):
        attempt = self.make_task(TaskStatus.PENDING)
        semaphore = task_service._get_task_semaphore()
        await semaphore.acquire()
        with patch.object(task_service, "_QUEUE_HEARTBEAT_INTERVAL_SECONDS", 0.01):
            async with asyncio.timeout(5):
                worker = asyncio.create_task(task_service._execute_transcribe_task(attempt))
                while self.task().status == TaskStatus.PENDING:
                    await asyncio.sleep(0.01)
                self.assertTrue(attempt.abort(TaskStatus.QUEUED, "cancel"))
                await worker
        semaphore.release()
        self.assertFalse(semaphore.locked())
        self.asr.transcribe_local_file.assert_not_called()

    async def test_shutdown_during_claim(self):
        attempt = self.make_task(TaskStatus.PENDING)
        started = threading.Event()
        proceed = threading.Event()
        original = Attempt.start

        def delayed_start(owner):
            started.set()
            if not proceed.wait(5):
                raise TimeoutError
            return original(owner)

        with patch.object(Attempt, "start", delayed_start):
            worker = asyncio.create_task(task_service._execute_transcribe_task(attempt))
            self.assertTrue(await asyncio.to_thread(started.wait, 5))
            worker.cancel()
            proceed.set()
            with self.assertRaises(asyncio.CancelledError):
                await worker
        self.assertEqual(self.task().status, TaskStatus.FAILED)
        self.assertFalse(task_service._get_task_semaphore().locked())

    async def test_agent_retry_dispatches_exact_attempt(self):
        self.make_task(TaskStatus.FAILED, task_id="retry_task")
        ctx = SimpleNamespace(session=self.sessions, user=self.user, loop=asyncio.get_running_loop(),
                              clear_choice=Mock(), push_card=Mock())
        args = agent_tools.RetryTaskArgs(task_id="retry_task")
        dispatched = asyncio.Event()
        with patch.object(task_service, "run_transcribe_task", new_callable=AsyncMock) as dispatch:
            dispatch.side_effect = lambda *_: dispatched.set()
            result = await asyncio.to_thread(agent_tools._retry_task_handler, ctx, args)
            self.assertTrue(result.ok)
            # call_soon_threadsafe 先入队，回调才创建协程。单次 sleep(0) 不保证完成这两步。
            await asyncio.wait_for(dispatched.wait(), timeout=5)
            dispatch.assert_awaited_once_with("retry_task", 2)
        self.assertEqual(self.task("retry_task").status, TaskStatus.PENDING)

    async def test_queue_capacity_does_not_hold_database_sessions(self):
        self.fake_audio(10)
        jobs = [self.make_task(TaskStatus.PENDING, task_id=f"test{i}") for i in range(4)]
        release = asyncio.Event()

        async def transcribe(path):
            await release.wait()
            return ASRResult("原文")

        self.asr.transcribe_local_file.side_effect = transcribe
        workers = [asyncio.create_task(task_service._execute_transcribe_task(job)) for job in jobs]
        try:
            async with asyncio.timeout(5):
                while True:
                    with self.sessions() as db:
                        queued = db.query(TranscribeTask).filter_by(status=TaskStatus.QUEUED).count()
                    if queued == 3 and self.asr.transcribe_local_file.await_count == 1:
                        break
                    await asyncio.sleep(0.01)
            self.assertEqual(self.sessions.kw["bind"].pool.checkedout(), 0)
        finally:
            release.set()
            await asyncio.gather(*workers)
        self.assertEqual(self.quota(), (40, 0, 60))
        self.assertTrue(all(self.task(a.task_id).status == TaskStatus.COMPLETED for a in jobs))

    async def test_url_input_survives_retry_but_old_result_cannot_publish(self):
        self.fake_audio()
        first = self.make_task(TaskStatus.PENDING)
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"task_type": TaskType.URL, "source_url": "fixture", "file_path": ""})

        async def download(**kwargs):
            path = Path(kwargs["output_dir"]) / "input.mp3"
            path.write_bytes(b"input")
            return str(path), "a/b"

        with patch.object(task_service, "extract_video_from_url", side_effect=download) as fetch:
            self.asr.transcribe_local_file.side_effect = BusinessException("first failed")
            await task_service._execute_transcribe_task(first)
            failed = self.task()
            self.assertEqual(failed.original_filename, "a_b")
            self.assertEqual(self.quota(), (0, 0, 100))
            with self.sessions() as db:
                new = Attempt("test", task_service.reset_task_for_retry(db, failed))
            self.asr.transcribe_local_file.side_effect = None
            await task_service._execute_transcribe_task(new)
            fetch.assert_awaited_once()
        self.assertEqual(Path(self.task().result_path).name, "attempt-2")
        self.assertEqual(Path(self.task().file_path).read_bytes(), b"input")
        self.assertEqual(self.quota(), (20, 0, 80))

    async def test_oss_publishes_only_verified_download(self):
        self.fake_audio()
        attempt = self.make_task(TaskStatus.PENDING)
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"file_path": "_uploading/test", "oss_key": "key", "use_oss": True})

        def download(key, path):
            Path(path).write_bytes(b"data")

        with patch.object(task_service, "download_to_local", download), patch.object(task_service, "delete_object") as delete:
            await task_service._execute_transcribe_task(attempt)
            delete.assert_called_once_with("key")
        self.assertEqual(Path(self.task().file_path).read_bytes(), b"data")
        self.assertEqual(self.task().status, TaskStatus.COMPLETED)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg")
    async def test_real_wav_duplicate_dispatch_and_index_failure(self):
        attempt = self.make_task(TaskStatus.PENDING)
        self.sync.side_effect = RuntimeError("index offline")
        with patch.object(settings.ffmpeg, "path", shutil.which("ffmpeg")):
            await asyncio.gather(*(task_service._execute_transcribe_task(attempt) for _ in range(2)))
        self.asr.transcribe_local_file.assert_awaited_once()
        self.sync.assert_not_called()
        with self.assertLogs(search_jobs.logger, "ERROR"):
            self.assertTrue(search_jobs.process_next())
        with self.sessions() as db:
            self.assertEqual(db.query(SearchJob).one().failures, 1)
        self.sync.side_effect = None
        with self.sessions.begin() as db:
            db.query(SearchJob).update({"ready_at": datetime.now()})
        self.assertTrue(search_jobs.process_next())
        self.assertFalse(search_jobs.process_next())
        current = self.task()
        self.assertEqual((current.status, current.smart_title), (TaskStatus.COMPLETED, "标题"))
        self.assertEqual(self.quota(), (1, 0, 99))
        folder = Path(current.result_path)
        self.assertEqual(folder.name, "attempt-1")
        self.assertTrue(Path(current.audio_path).is_file())
        self.assertEqual((folder / "transcript.txt").read_text(encoding="utf-8"), "原文")
        self.assertEqual((folder / "optimized.txt").read_text(encoding="utf-8"), "优化")
        with self.sessions() as db:
            await task_router.delete_task("test", self.user, db)
        self.assertFalse(folder.exists())
        self.assertEqual(self.quota(), (1, 0, 99))

    async def test_delete_releases_and_only_removes_owned_chunks(self):
        attempt = self.make_task()
        attempt.reserve(35)
        parent = settings.storage.dated_audio_dir / "test"
        chunks = parent / "chunks"
        chunks.mkdir(parents=True)
        audio = parent / "legacy.wav"
        audio.touch()
        (chunks / "chunk_001.wav").touch()
        (chunks / "other.wav").touch()
        other = settings.storage.dated_result_dir / "other"
        other.mkdir(parents=True)
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"audio_path": str(audio), "result_path": str(other)})
        with self.sessions() as db:
            await task_router.delete_task("test", self.user, db)
        self.assertEqual(self.quota(), (0, 0, 100))
        self.assertFalse(audio.exists())
        self.assertFalse((chunks / "chunk_001.wav").exists())
        self.assertTrue((chunks / "other.wav").exists())
        self.assertTrue(other.exists())
        with self.assertRaises(AttemptStopped):
            await attempt.checkpoint()

    async def test_split_failure_cleans_partial_files(self):
        self.fake_audio(3100)
        attempt = self.make_task(TaskStatus.PENDING)
        with self.sessions.begin() as db:
            db.query(UserQuota).update({"monthly_limit_seconds": 5000})

        async def split(audio, folder, duration):
            (Path(folder) / "chunk_001.wav").touch()
            raise BusinessException("split failed")

        with patch.object(task_service, "split_audio", split):
            await task_service._execute_transcribe_task(attempt)
        self.assertEqual(self.task().error_message, "split failed")
        self.assertEqual(self.quota(), (0, 0, 5000))
        self.assertFalse(list(settings.storage.audio_dir.rglob("*.wav")))

    async def test_overlapping_uploads_publish_once(self):
        self.make_task(TaskStatus.UPLOADING)

        async def upload(data):
            async def stream():
                yield data[:2]
                await asyncio.sleep(0)
                yield data[2:]
            with self.sessions() as db:
                return await task_router.upload_file_chunk("test", SimpleNamespace(stream=stream),
                                                           0, 0, 4, self.user, db)

        await asyncio.gather(upload(b"ABCD"), upload(b"1234"))
        stale = self.task()
        background = BackgroundTasks()
        with self.sessions() as db:
            task_router.complete_chunked_upload(background, "test", self.user, db)
            task_router.complete_chunked_upload(background, "test", self.user, db)
            with self.assertRaises(HTTPException) as error:
                task_service.finalize_upload(db, stale, "stale", 4)
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(len(background.tasks), 1)
        self.assertEqual(background.tasks[0].args, ("test", 1))
        self.assertIn(Path(self.task().file_path).read_bytes(), (b"ABCD", b"1234"))

    async def test_title_retry_first_result_wins(self):
        self.make_task(TaskStatus.COMPLETED)
        folder = settings.storage.dated_result_dir / "test"
        folder.mkdir(parents=True)
        (folder / "transcript.txt").write_text("原文", encoding="utf-8")
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"result_path": str(folder)})
        background = BackgroundTasks()
        with self.sessions() as db:
            await task_router.retry_smart_title("test", background, self.user, db)
            await task_router.retry_smart_title("test", background, self.user, db)
        self.llm.generate_title.side_effect = ["生效的标题", "迟到的标题"]
        with (patch("app.database.SessionLocal", self.sessions),
              patch("app.services.llm_service.LLMTextService", return_value=self.llm)):
            await background()
        self.assertEqual(self.task().smart_title, "生效的标题")
        self.assertTrue(search_jobs.process_next())
        self.sync.assert_called_once()

    async def test_alert_cannot_mark_next_failure(self):
        attempt = self.make_task()
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"created_at": datetime.now() - timedelta(days=2)})
        self.assertTrue(attempt.abort(TaskStatus.PROCESSING, "测试故障"))

        def send(tasks):
            self.assertEqual(len(tasks), 1)
            with self.sessions() as db:
                number = task_service.reset_task_for_retry(db, self.task())
            self.assertTrue(Attempt("test", number).abort(TaskStatus.PENDING, "第二轮故障"))

        with (patch.object(failure_alert_task, "SessionLocal", self.sessions),
              patch.object(failure_alert_task, "send_failure_alert", side_effect=send) as mail):
            await failure_alert_task.check_and_alert()
        mail.assert_called_once()
        self.assertEqual(self.task().error_message, "第二轮故障")
        self.assertFalse(self.task().alerted)

    async def test_cancellation_sends_no_failure_mail(self):
        self.make_task()
        with self.sessions() as db:
            await task_router.cancel_task("test", self.user, db)
        with (patch.object(failure_alert_task, "SessionLocal", self.sessions),
              patch.object(failure_alert_task, "send_failure_alert") as mail):
            await failure_alert_task.check_and_alert()
        mail.assert_not_called()
        self.assertTrue(self.task().alerted)

    def test_empty_chunk_keeps_absolute_timeline(self):
        phrase = ASRResult("一句", [{"text": "一句", "start_time": 1000, "end_time": 1200}])
        result = BaseASRService._merge_chunk_results([phrase, phrase, ASRResult(""), phrase])
        self.assertEqual([item["start_time"] for item in result.utterances], [1000, 3001000, 9001000])
        self.assertIn("02:30:01,000 --> 02:30:01,200", task_service._generate_srt(result.utterances))
        self.assertEqual(phrase.utterances[0]["start_time"], 1000)
