"""测试专用空库。迁移在独立实例运行，禁止接收业务数据库。"""
import os
import re
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect

from app.migrations import STEPS, applied_versions, migrate, migration_lock, v002_execution
from app.models import Base

TEST_URL = os.environ.get("Y2W_TEST_MIGRATION_URL")


@unittest.skipUnless(TEST_URL, "需要独立空库 Y2W_TEST_MIGRATION_URL")
class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = create_engine(TEST_URL)
        cls.addClassCleanup(engine.dispose)
        if (engine.dialect.name != "mysql" or not re.fullmatch(r"y2w_test_[0-9a-f]{12}", engine.url.database or "")
                or inspect(engine).get_table_names()):
            raise RuntimeError("必须使用新建的空 MySQL 测试库")
        cls.engine = engine

    def test_empty_interruption_retry_and_replay(self):
        with patch.object(v002_execution, "validate", side_effect=RuntimeError("模拟 DDL 后断电")):
            with self.assertRaisesRegex(RuntimeError, "DDL"):
                migrate(self.engine)
        with self.engine.connect() as conn:
            self.assertEqual(applied_versions(conn), [STEPS[0].VERSION])
            self.assertTrue(inspect(conn).has_table("task_quota"))
        migrate(self.engine)
        migrate(self.engine)
        with self.engine.connect() as conn:
            self.assertEqual(applied_versions(conn), [step.VERSION for step in STEPS])
            self.assertTrue(set(Base.metadata.tables) <= set(inspect(conn).get_table_names()))

    def test_named_lock_blocks_second_upgrader(self):
        with migration_lock(self.engine):
            with self.assertRaisesRegex(RuntimeError, "迁移锁"):
                migrate(self.engine, timeout=0)

    def test_unknown_version_refuses_downgrade(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS y2w_schema_migration (version VARCHAR(64) PRIMARY KEY,"
                " applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB"
            )
            conn.exec_driver_sql("INSERT INTO y2w_schema_migration (version) VALUES ('999_future')")
        try:
            with self.assertRaisesRegex(RuntimeError, "版本未知"):
                migrate(self.engine)
        finally:
            with self.engine.begin() as conn:
                conn.exec_driver_sql("DELETE FROM y2w_schema_migration WHERE version='999_future'")
