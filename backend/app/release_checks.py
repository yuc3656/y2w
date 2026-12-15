"""生产包兼容上一版的懒加载资源；就绪检查与存活检查独立。"""
import logging
import os
from pathlib import Path
from tempfile import TemporaryFile

from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

logger = logging.getLogger(__name__)


class ReleaseAssets(StaticFiles):
    def __init__(self, dist: Path):
        super().__init__(directory=dist / "assets")
        previous = dist.parent / "previous-assets"
        self.previous = StaticFiles(directory=previous) if previous.is_dir() else None

    def lookup_path(self, path):
        # 复用 StaticFiles 的路径检查。仅当前包缺失时查找上一版的静态资源。
        result = super().lookup_path(path)
        if result[1] is None and self.previous is not None:
            return self.previous.lookup_path(path)
        return result

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 206, 304):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def check_storage(storage, *, probe_write=False):
    for folder in (storage.upload_dir, storage.audio_dir, storage.result_dir,
                   storage.covers_dir, storage.feedback_dir):
        if not folder.is_dir() or not os.access(folder, os.R_OK | os.W_OK):
            raise OSError(f"Storage unavailable: {folder}")
        if probe_write:
            # 仅在应用启动时实际试写，公开检查不创建文件。
            with TemporaryFile(dir=folder) as probe:
                probe.write(b"ok")
                probe.seek(0)
                if probe.read() != b"ok":
                    raise OSError(f"Storage probe failed: {folder}")


def is_ready(engine, storage):
    try:
        check_storage(storage)
        with engine.connect() as conn:
            conn.execute(text("SELECT task_id, attempt_no FROM transcribe_task LIMIT 0"))
            conn.execute(text("SELECT kind, target FROM search_job LIMIT 0"))
        return True
    except Exception:
        logger.exception("生产就绪检查失败")
        return False
