"""隔离验证新版静态资源回退和运行就绪检查。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.config import StorageConfig
from app.release_checks import ReleaseAssets, check_storage, is_ready


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.storage = StorageConfig(base_path=str(self.root))
        self.storage.ensure_dirs()

    def test_old_tab_can_load_previous_hashed_files(self):
        dist = self.root / "dist"
        assets = dist / "assets"
        assets.mkdir(parents=True)
        previous = self.root / "previous-assets"
        previous.mkdir()
        names = ["TaskDetailView-4SFwYxcp.js", "TaskDetailView-DfWXgh1f.css"]
        for file in names:
            (previous / file).write_bytes(b"previous")
        (assets / "same.js").write_bytes(b"new")
        (previous / "same.js").write_bytes(b"old")
        app = FastAPI()
        app.mount("/assets", ReleaseAssets(dist))
        with TestClient(app) as client:
            for file in names:
                res = client.get("/assets/" + file)
                self.assertEqual(res.content, b"previous")
                self.assertIn("immutable", res.headers["cache-control"])
            self.assertEqual(client.get("/assets/same.js").content, b"new")
            missing = client.get("/assets/missing.js")
            self.assertEqual(missing.status_code, 404)
            self.assertNotIn("immutable", missing.headers.get("cache-control", ""))

    def test_missing_database_table_or_missing_folder_is_not_ready(self):
        db = create_engine("sqlite://", poolclass=StaticPool)
        self.addCleanup(db.dispose)
        with db.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE transcribe_task (task_id TEXT,attempt_no INTEGER)")
        with self.assertLogs("app.release_checks", level="ERROR"):
            self.assertFalse(is_ready(db, self.storage))
        with db.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE search_job (kind TEXT,target TEXT)")
        self.assertTrue(is_ready(db, self.storage))
        self.storage.audio_dir.rmdir()
        with self.assertLogs("app.release_checks", level="ERROR"):
            self.assertFalse(is_ready(db, self.storage))

    def test_probe_write_is_startup_only(self):
        before = set(self.root.rglob("*"))
        check_storage(self.storage, probe_write=True)
        self.assertEqual(set(self.root.rglob("*")), before)
        with patch("app.release_checks.TemporaryFile", side_effect=PermissionError):
            check_storage(self.storage)
            with self.assertRaises(PermissionError):
                check_storage(self.storage, probe_write=True)
