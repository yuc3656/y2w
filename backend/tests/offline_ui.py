"""Exercise the real Vue build and selected FastAPI routers without production data or paid calls.

Standalone process only. Bind to an ephemeral loopback port, using SQLite and a synthetic
user. The upload reaches real storage and dispatch, where transcription is intercepted.
"""

import asyncio
import atexit
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.mysql import MEDIUMTEXT
import uvicorn

from app import database as db
from app.config import settings
from app.models import (
    Base,
    TranscribeTask as T,
    TaskStatus as S,
    UserQuota as Q,
    SysUser as U,
    UserType,
    UserConfig,
    TaskNote,
)
from app.release_checks import ReleaseAssets
from app.routers import (
    task_router as tasks,
    note_router,
    user_router,
    feedback_router,
    auth_router,
    asr,
)
from app.services import document_search_service as ds

if (
    __name__ != "__main__"
    or settings.database.port != 1
    or settings.database.host != "127.0.0.1"
):
    raise RuntimeError("Run using verify.ps1 in the isolated test environment")

logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
compiles(BigInteger, "sqlite")(lambda *a, **kw: "INTEGER")
compiles(MEDIUMTEXT, "sqlite")(lambda *a, **kw: "TEXT")
tmp = tempfile.TemporaryDirectory()
settings.storage.base_path = tmp.name
root = Path(tmp.name)
db.engine = create_engine("sqlite:///" + str(root / "audit.sqlite"))
atexit.register(tmp.cleanup)
atexit.register(db.engine.dispose)
db.SessionLocal.configure(bind=db.engine)
Base.metadata.create_all(db.engine)
session = db.SessionLocal


def add(task_id, status, user_no=None):
    (root / "input.mp3").touch()
    with session() as s:
        s.add(
            T(
                user_no=user_no,
                task_id=task_id,
                status=status,
                original_filename="a.mp3",
                file_path=str(root / "input.mp3"),
                result_path=str(settings.storage.dated_result_dir / task_id)
                if status == S.COMPLETED
                else None,
            )
        )
        s.commit()


with session() as s:
    s.add(U(user_no=1, username="fixture", user_type=UserType.USER))
    now = datetime.now()
    s.add(
        Q(
            user_no=1,
            period_year=now.year,
            period_month=now.month,
            monthly_limit_seconds=100,
            used_seconds=0,
            limit_manually_set=True,
        )
    )
    s.commit()

app = FastAPI()
front = Path.cwd().parent / "frontend"
dist = front / ".verify" / "races"
settings.storage.ensure_dirs()
settings.search.enabled = False
ds.delete_search_task = Mock(return_value=True)
upload_events = []


async def record_task(task_id, attempt_no):
    assert attempt_no == 1
    with session() as s:
        item = s.query(T).filter_by(task_id=task_id).one()
        upload_events.append((item.status.value, Path(item.file_path).stat().st_size))


tasks.run_transcribe_task = record_task
demo = "y2w_fixture000001"
add(demo, S.COMPLETED, 1)
results = settings.storage.dated_result_dir / demo
results.mkdir(parents=True)
(results / "transcript.txt").write_text("这是任务正文。" * 60, encoding="utf8")
with session() as s:
    user = s.query(U).one()
    user.default_asr_model = "doubao_v2"
    s.add(UserConfig(user_no=1, config_key="theme", config_value="graphite"))
    s.add(
        TaskNote(
            task_id=demo,
            content="# 本地测试笔记\n\n测试正文。",
            sort_order=1,
            version=1,
        )
    )
    s.commit()
    s.refresh(user)
    s.expunge(user)


if sys.argv[1:] == ["--agent"]:
    # 现有助手检查会写入并还原昵称和阅读设置，必须在临时库内执行。
    from app.scripts import check_agent

    add("y2w_failed000001", S.FAILED, 1)
    sys.argv = [sys.argv[0]]
    sys.exit(check_agent.main())

assert (dist / "index.html").exists()


def fixture_user():
    return user


app.dependency_overrides[auth_router.get_current_user_dep] = fixture_user
app.dependency_overrides[auth_router.get_optional_user_dep] = fixture_user
for module in [tasks, note_router, user_router, feedback_router]:
    app.include_router(module.router)


@app.get("/api/auth/me")
def me():
    return user.to_dict()


@app.get("/api/auth/captcha")
def captcha():
    return {"disabled": True}


@app.get("/api/asr/models")
def models():
    return asr.ASR_MODELS


@app.get("/api/history/recent")
def history():
    return {"items": []}


@app.put("/api/history/{task_id}")
def save_history(task_id: str):
    return {}


@app.get("/api/agent/config")
def config():
    return {"enabled": True, "limits": {"max_input_chars": 1000}}


@app.post("/api/agent/chat")
def chat():
    async def stream():
        for event, data in [
            ("meta", {"conversation_id": "fixture"}),
            ("text", {"delta": "这是本地测试的流式回复。"}),
            ("text", {"delta": "第二段已送达。"}),
            ("done", {"message_id": "test"}),
        ]:
            yield "data: " + json.dumps(dict(event=event, data=data)) + "\n\n"
            await asyncio.sleep(0.08)

    return StreamingResponse(stream(), media_type="text/event-stream")


app.mount("/assets", ReleaseAssets(dist))


@app.get("/{path:path}")
def index(path: str):
    return FileResponse(dist / "index.html")


with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    try:
        env = dict(
            os.environ,
            VERIFY_TASK=demo,
            VERIFY_UPLOAD="1",
            VERIFY_TOKEN="offline-fixture",
            VERIFY_BASE=f"http://127.0.0.1:{port}",
        )
        p = subprocess.run(
            [shutil.which("npm.cmd"), "run", "verify:ui"],
            cwd=front,
            env=env,
            timeout=170,
        )
        print("real upload dispatch (status, bytes):", upload_events)
        with session() as s:
            assert s.query(T).count() == 1
            assert s.query(TaskNote).count() == 1
        assert upload_events == [("pending", 32044)]
        sys.exit(p.returncode)
    finally:
        server.should_exit = True
        thread.join(5)
