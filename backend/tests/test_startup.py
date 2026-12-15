"""在独立子进程测试完整 FastAPI 生命周期，不复用单元测试进程中的全局引擎。"""
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

TEST_URL = os.environ.get("Y2W_TEST_STARTUP_URL")


@unittest.skipUnless(TEST_URL, "需要独立空库 Y2W_TEST_STARTUP_URL")
class StartupTest(unittest.TestCase):
    def test_startup_replay_and_readiness(self):
        url = make_url(TEST_URL)
        self.assertEqual(url.drivername, "mysql+pymysql")
        self.assertEqual(url.host, "127.0.0.1")
        self.assertGreater(url.port, 10240)
        self.assertRegex(url.database, r"^y2w_test_[0-9a-f]{12}$")
        engine = create_engine(url)
        self.addCleanup(engine.dispose)
        self.assertFalse(inspect(engine).get_table_names())
        backend = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            env = dict(
                os.environ, PYTHONPATH=str(backend), Y2W_CONFIG=str(backend / "config.yaml"),
                Y2W_DB_HOST=url.host, Y2W_DB_PORT=str(url.port), Y2W_DB_DATABASE=url.database,
                Y2W_DB_USERNAME=url.username, Y2W_DB_PASSWORD=url.password,
                Y2W_TOP_USERNAME="testowner", Y2W_TOP_PASSWORD=secrets.token_hex(18),
                Y2W_STORAGE_BASE_PATH=Path(folder).as_posix(), Y2W_LOG_DIR=Path(folder, "logs").as_posix(),
                Y2W_SERVER_PORT="13807", Y2W_SEARCH_ENABLED="false", Y2W_EMAIL_ENABLED="false",
            )
            subprocess.run([sys.executable, __file__], env=env, cwd=backend, check=True, timeout=80)


if __name__ == "__main__":
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.database import engine
    from app.main import app
    from app.migrations import STEPS, applied_versions

    if (not TEST_URL or engine.url != make_url(TEST_URL) or not re.fullmatch(
            r"y2w_test_[0-9a-f]{12}", settings.database.database)):
        raise RuntimeError("测试库不匹配")
    with patch("app.tasks.start_scheduler", return_value=[]), patch("app.services.sensevoice_service.preload_model"):
        for _ in range(2):
            with TestClient(app) as client:
                assert client.get("/api/health").json()["status"] == "running"
                assert client.get("/api/ready").json() == {"status": "ready"}
                assert client.get("/api/documents/libraries/shared?page_size=1").json()["total"] == 0
                with engine.connect() as conn:
                    assert applied_versions(conn) == [step.VERSION for step in STEPS]
                    assert conn.exec_driver_sql("SELECT COUNT(*) FROM sys_user").scalar_one() == 1
                settings.storage.audio_dir.rmdir()
                with unittest.TestCase().assertLogs("app.release_checks", level="ERROR"):
                    assert client.get("/api/ready").status_code == 503
                assert client.get("/api/health").status_code == 200
    engine.dispose()
