"""仅接受显式提供的空测试库。运行后保留测试数据，由临时实例所有者回收。"""

import asyncio
import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import patch
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateTable

from app.config import settings
from app.database import ensure_search_job_schema, ensure_task_execution_schema
from app.migrations import migrate
from app.exceptions import BusinessException
from app.models import SearchJob, SysUser, TaskQuota, TaskStatus, TranscribeTask, UserQuota, UserType
from app.routers import user_router
from app.services import task_execution as execution
from app.services.search_jobs import enqueue_search
from app.services.task_execution import Attempt, AttemptStopped
from app.services.task_service import reset_task_for_retry

TEST_URL = os.environ.get("Y2W_TEST_MYSQL_URL")


def race(*operations):
    barrier = Barrier(len(operations))

    def run(operation):
        barrier.wait(timeout=10)
        return operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


@unittest.skipUnless(TEST_URL, "需要独立空 MySQL 实例的 Y2W_TEST_MYSQL_URL")
class MySQLExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = create_engine(TEST_URL)
        cls.addClassCleanup(engine.dispose)
        if (engine.dialect.name != "mysql" or not re.fullmatch(r"y2w_test_[0-9a-f]{12}", engine.url.database or "")
                or inspect(engine).get_table_names()):
            raise RuntimeError("必须使用新建的空 MySQL 测试库")
        cls.engine = engine
        cls.sessions = sessionmaker(bind=engine, autoflush=False)
        factory = patch.object(execution, "SessionLocal", cls.sessions)
        factory.start()
        cls.addClassCleanup(factory.stop)

        SysUser.__table__.create(engine)
        UserQuota.__table__.create(engine)
        ddl = str(CreateTable(TranscribeTask.__table__).compile(engine))
        with engine.begin() as conn:
            conn.exec_driver_sql("\n".join(line for line in ddl.splitlines() if "attempt_no" not in line))
            for status in TaskStatus:
                conn.execute(text("""
                    INSERT INTO transcribe_task
                    (task_id, task_type, original_filename, file_path, result_path, status,
                     upload_received_bytes, use_oss, alerted, created_at, updated_at)
                    VALUES (:tid, 'UPLOAD', '旧音频.wav', 'old.wav', 'old/results', :status,
                            15, 0, 1, '2025-01-01', '2025-02-01')
                """), dict(tid="legacy_" + status.value, status=status.name))
            conn.execute(text("""
                INSERT INTO user_quota (user_no, monthly_limit_seconds, used_seconds, period_year,
                    period_month, unlimited, limit_manually_set) VALUES (99, 500, 123, 2025, 11, 0, 1)
            """))
            cls.old_tasks = conn.execute(text("SELECT * FROM transcribe_task ORDER BY id")).mappings().all()
            cls.old_quota = conn.execute(text("SELECT * FROM user_quota")).one()
        with engine.begin() as conn:
            conn.exec_driver_sql("""
                CREATE TABLE task_note (
                    id BIGINT PRIMARY KEY, task_id VARCHAR(64) NOT NULL,
                    content TEXT NOT NULL, version INT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY keep_this (id, task_id), UNIQUE KEY old_single_note (task_id)
                ) ENGINE=InnoDB
            """)
            conn.exec_driver_sql("INSERT INTO task_note (id,task_id,content,version) VALUES (1,'note','历史正文',3)")
        migrate(engine)

    def test_replay_keeps_note_and_unrelated_unique_index(self):
        migrate(self.engine)
        inspector = inspect(self.engine)
        indexes = {i["name"]: i for i in inspector.get_indexes("task_note")}
        self.assertNotIn("old_single_note", indexes)
        self.assertTrue(indexes["keep_this"]["unique"])
        self.assertEqual(indexes["idx_task_note_task_id"]["column_names"], ["task_id"])
        with self.engine.connect() as conn:
            self.assertEqual(tuple(conn.exec_driver_sql(
                "SELECT id,task_id,content,version,sort_order FROM task_note WHERE id=1"
            ).one()), (1, "note", "历史正文", 3, 0))

    def test_replay_preserves_every_legacy_column(self):
        ensure_task_execution_schema(self.engine)
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT * FROM transcribe_task WHERE task_id LIKE 'legacy%' ORDER BY id"))
            actual = [dict(row) for row in rows.mappings()]
            self.assertEqual([row.pop("attempt_no") for row in actual], [1] * len(TaskStatus))
            self.assertEqual(actual, self.old_tasks)
            self.assertEqual(conn.execute(text("SELECT * FROM user_quota WHERE user_no=99")).one(), self.old_quota)
            self.assertEqual(conn.scalar(text("SELECT COUNT(*) FROM task_quota WHERE task_id LIKE 'legacy%'")), 0)

    def make_pair(self, number, *, first=False, role=UserType.USER):
        now = datetime.now()
        pair = [Attempt(f"task_{number}_{i}", 1) for i in range(2)]
        with self.sessions.begin() as db:
            db.add(SysUser(user_no=number, username=f"user{number}", user_type=role, phone="123", phone_verified=True))
            if not first:
                db.add(UserQuota(user_no=number, period_year=now.year, period_month=now.month,
                                 monthly_limit_seconds=100, limit_manually_set=True))
            for a in pair:
                db.add(TranscribeTask(task_id=a.task_id, user_no=number, original_filename="a", file_path="a",
                                      task_type="URL", source_url="fixture", status=TaskStatus.PROCESSING))
        return pair

    def test_competing_reservations(self):
        a, b = self.make_pair(1)

        def reserve(attempt):
            try:
                attempt.reserve(60)
                return attempt
            except BusinessException:
                return None

        winners = [item for item in race(lambda: reserve(a), lambda: reserve(b)) if item]
        self.assertEqual(len(winners), 1)
        with self.sessions() as db:
            self.assertEqual(db.query(TaskQuota).filter_by(user_no=1).one().seconds, 60)

    def test_search_enqueue_concurrent_upsert_and_rollback(self):
        def edit():
            with self.sessions.begin() as db:
                enqueue_search(db, "task", "shared")

        with patch.object(settings.search, "enabled", True):
            race(edit, edit, edit, edit)
            with self.sessions() as db:
                previous = db.query(SearchJob).filter_by(target="shared").one().revision
                enqueue_search(db, "task", "shared")
                db.rollback()
            ensure_search_job_schema(self.engine)
            with self.sessions() as db:
                self.assertEqual(db.query(SearchJob).filter_by(target="shared").one().revision, previous)
            edit()
            with self.sessions() as db:
                self.assertNotEqual(db.query(SearchJob).filter_by(target="shared").one().revision, previous)

    def test_first_use_and_concurrent_settlement(self):
        a, b = self.make_pair(2, first=True)
        with patch.object(settings.user_quota, "default_monthly_limit_seconds", 100):
            race(lambda: a.reserve(40), lambda: b.reserve(60))
            race(lambda: a.complete("a", "a"), lambda: b.complete("b", "b"))
        with self.sessions() as db:
            self.assertEqual(db.query(UserQuota).filter_by(user_no=2).one().used_seconds, 100)
            self.assertEqual(db.query(TaskQuota).filter_by(user_no=2, state="settled").count(), 2)

    def test_completion_racing_cancel(self):
        a, _ = self.make_pair(3)
        a.reserve(52)

        def complete():
            try:
                a.complete("audio", "result")
                return True
            except AttemptStopped:
                return False

        completed, cancelled = race(complete, lambda: a.abort(TaskStatus.PROCESSING, "cancel"))
        self.assertNotEqual(completed, cancelled)
        with self.sessions() as db:
            self.assertEqual(db.query(UserQuota).filter_by(user_no=3).one().used_seconds, 52 if completed else 0)
            self.assertEqual(db.get(TaskQuota, (a.task_id, 1)).state, "settled" if completed else "released")
            task = db.query(TranscribeTask).filter_by(task_id=a.task_id).one()
            self.assertEqual(task.status, TaskStatus.COMPLETED if completed else TaskStatus.FAILED)
            self.assertEqual(task.result_path, "result" if completed else None)

    def test_retry_from_two_snapshots(self):
        a, _ = self.make_pair(4)
        a.abort(TaskStatus.PROCESSING, "cancel")
        ready = Barrier(2)

        def retry():
            with self.sessions() as db:
                task = a.rows(db, TaskStatus.FAILED).one()
                ready.wait(timeout=10)
                try:
                    return reset_task_for_retry(db, task)
                except ValueError:
                    return None

        self.assertCountEqual(race(retry, retry), [2, None])
        new = Attempt(a.task_id, 2)
        self.assertEqual(sum(race(a.queue, new.queue, new.queue)), 1)
        self.assertEqual(sum(t is not None for t in race(new.start, new.start)), 1)

    def test_unlimited_concurrent_jobs(self):
        a, b = self.make_pair(5, first=True, role=UserType.TOP)
        race(lambda: a.reserve(60000), lambda: b.reserve(60000))
        race(lambda: a.complete("a", "a"), lambda: b.complete("b", "b"))
        with self.sessions() as db:
            quota = db.query(UserQuota).filter_by(user_no=5).one()
            self.assertTrue(quota.unlimited)
            self.assertEqual(quota.used_seconds, 0)
            self.assertEqual(db.query(TaskQuota).filter_by(user_no=5, state="settled", seconds=0).count(), 2)

    def test_admin_limit_edit_uses_current_reservations(self):
        a, _ = self.make_pair(6)
        with self.sessions() as db:
            # 模拟鉴权查询已经建立 RR 快照，另一个连接随后提交预占。
            db.query(SysUser).filter_by(user_no=6).one()
            a.reserve(45)
            body = user_router.SetQuotaRequest(user_no=6, used_seconds=0, monthly_limit_seconds=40)
            admin = SimpleNamespace(user_type=UserType.ADMIN)
            with self.assertRaises(HTTPException) as error:
                asyncio.run(user_router.reset_user_quota(body, admin, db))
            self.assertEqual(error.exception.status_code, 409)

    def test_rollover_under_load(self):
        a, b = self.make_pair(7)
        with self.sessions.begin() as db:
            quota = db.query(UserQuota).filter_by(user_no=7).one()
            quota.period_year -= 1
            quota.used_seconds = 99
        with patch.object(settings.user_quota, "default_monthly_limit_seconds", 150):
            race(lambda: a.reserve(60), lambda: b.reserve(90))
            race(lambda: a.complete("a", "a"), lambda: b.complete("b", "b"))
        with self.sessions() as db:
            quota = db.query(UserQuota).filter_by(user_no=7).one()
            self.assertFalse(quota.limit_manually_set)
            self.assertEqual((quota.used_seconds, quota.monthly_limit_seconds), (150, 150))
