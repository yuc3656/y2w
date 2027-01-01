"""历史媒体归档。业务库只读；本地清单先提交，才允许逐文件清理。"""
import json
import logging
import os
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager, closing
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import or_, select

from app.config import settings
from app.database import SessionLocal
from app.models.task import TaskStatus, TranscribeTask as Task
from app.services.archive_files import ArchiveDisk, Conflict, Offline, archive_relative, checked, checksum, fingerprint

logger = logging.getLogger(__name__)
TASK_ID = re.compile(r"y2w_[a-f0-9]{16}")
FIELDS = (Task.task_id, Task.status, Task.updated_at, Task.attempt_no, Task.file_path, Task.audio_path)


@contextmanager
def _exclusive(folder):
    """进程异常退出时系统会释放锁。"""
    folder.mkdir(exist_ok=True)
    with (folder / "run.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("已有媒体归档或恢复任务运行中") from exc
        yield


def _open_index(folder):
    db = sqlite3.connect(folder / "index.sqlite3", isolation_level=None)
    db.execute("""CREATE TABLE IF NOT EXISTS task_media_archive (
        task_id TEXT PRIMARY KEY, manifest TEXT NOT NULL, state TEXT NOT NULL,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("CREATE TABLE IF NOT EXISTS scheduled (day TEXT PRIMARY KEY)")
    return db


def _save(db, task_id, manifest, state):
    db.execute("INSERT OR REPLACE INTO task_media_archive(task_id,manifest,state) VALUES(?,?,?)",
               (task_id, manifest, state))


def _media_paths(base, row):
    tid = row.task_id
    if not TASK_ID.fullmatch(tid) or not row.file_path or not row.audio_path:
        raise Conflict("缺少媒体路径或任务编号不合法")
    paths = []
    for kind, raw in (("uploads", row.file_path), ("audio", row.audio_path)):
        path = Path(raw)
        if not path.is_relative_to(base / kind):
            raise Conflict("源路径越界")
        owner = path.parent
        if owner.name == f"attempt-{row.attempt_no}":
            owner = owner.parent
        # 旧版上传也可能直接位于日期目录，文件名带完整任务编号。
        legacy = (kind == "uploads" and path.name.startswith(tid + "_")
                  and re.fullmatch(r"\d{4}/\d{2}/\d{2}", path.parent.relative_to(base / kind).as_posix()))
        if owner.name != tid and not legacy:
            raise Conflict("目录不属于该任务")
        paths.append(path.relative_to(base).as_posix())
    audio = checked(base, paths[1])
    if audio.parent.name == tid:
        chunks = checked(base, (audio.parent / "chunks").relative_to(base).as_posix())
        if chunks.is_dir():
            paths.extend(sorted(p.relative_to(base).as_posix() for p in chunks.iterdir()
                                if re.fullmatch(r"chunk_\d+\.wav", p.name)))
    return paths


class MediaArchive:
    def __init__(self, cfg=settings.archive, storage=settings.storage, sessions=SessionLocal):
        self.base = Path(storage.base_path).resolve(strict=True)
        self.disk = ArchiveDisk(cfg, self.base)
        self.folder = checked(self.base, ".media-archive")
        self.sessions = sessions

    def _snapshot(self, row, refs, cutoff, pending):
        paths = _media_paths(self.base, row)
        if pending and not set(paths) <= pending.keys():
            raise Conflict("待清理期间文件列表变动")
        local = {}
        for i, rel in enumerate(paths):
            path = checked(self.base, rel)
            if refs[path] != (1 if i < 2 else 0):
                raise Conflict("文件引用不唯一")
            if pending and not path.exists():
                continue
            stamp = fingerprint(path)
            if stamp[1] >= cutoff.timestamp() * 1e9:
                raise Conflict("文件仍在保留期内")
            local[rel] = stamp
        return local

    def _confirm(self, row, local):
        # 复制大文件期间不占用数据库连接。删除前重新查询状态、轮次和其他任务的引用。
        names = [str(self.base / rel) for rel in local]
        with self.sessions() as session:
            current = session.execute(select(*FIELDS).where(Task.task_id == row.task_id)).one_or_none()
            other = session.scalar(select(Task.task_id).where(
                Task.task_id != row.task_id, or_(Task.file_path.in_(names), Task.audio_path.in_(names))
            ).limit(1))
        if row != current or other:
            raise Conflict("任务状态或媒体引用变化")
        for rel, stamp in local.items():
            if fingerprint(checked(self.base, rel)) != stamp:
                raise Conflict("源文件发生变化")

    def _archive(self, db, row, local, pending, stop):
        disk = self.disk
        files = dict(pending)
        locations = {rel: archive_relative(rel) for rel in dict.fromkeys([*files, *local])}
        disk.require_space(sum(v[0] for rel, v in local.items()
                               if not checked(disk.root, locations[rel]).exists()))
        targets = {}
        for rel, location in locations.items():
            if stop and stop.is_set():
                raise InterruptedError("归档已取消")
            target = checked(disk.root, location)
            if rel in local:
                digest = disk.transfer(checked(self.base, rel), target)
                item = {"size": local[rel][0], "sha256": digest}
                if location != rel:
                    item["archive_path"] = location
                if rel in files and files[rel] != item:
                    raise Conflict("待清理文件内容变化")
                files[rel] = item
            elif checksum(target) != files[rel]["sha256"]:
                raise Conflict("已归档文件损坏")
            targets[rel] = fingerprint(target)
        data = json.dumps({"task_id": row.task_id, "disk_id": disk.cfg.disk_id, "files": files},
                          ensure_ascii=False, sort_keys=True, indent=2)
        disk.manifest(row.task_id, data.encode())
        self._confirm(row, local)
        _save(db, row.task_id, data, "verified")
        for rel, stamp in targets.items():
            if fingerprint(checked(disk.root, locations[rel])) != stamp:
                raise Conflict("归档文件发生变化")
        for rel, stamp in local.items():
            if stop and stop.is_set():
                raise InterruptedError("归档已取消")
            src = checked(self.base, rel)
            disk.check()
            if fingerprint(src) != stamp or fingerprint(checked(disk.root, locations[rel])) != targets[rel]:
                raise Conflict("清理前文件发生变化")
            src.unlink()
        _save(db, row.task_id, data, "cleaned")

    def restore(self, task_id):
        self.disk.check()
        with _exclusive(self.folder), closing(_open_index(self.folder)) as db:
            record = db.execute("SELECT manifest FROM task_media_archive WHERE task_id=?", (task_id,)).fetchone()
            if not record or not TASK_ID.fullmatch(task_id):
                raise ValueError("未找到本机归档记录")
            data = json.loads(record[0])
            if data["disk_id"] != self.disk.cfg.disk_id or data["task_id"] != task_id:
                raise Conflict("归档盘或任务不匹配")
            # 恢复前检查整组文件，避免最后一个文件冲突时已经恢复了一半。
            for rel, item in data["files"].items():
                if (not rel.startswith(("uploads/", "audio/"))
                        or checksum(checked(self.disk.root, item.get("archive_path", rel))) != item["sha256"]):
                    raise Conflict(f"归档内容不匹配: {rel}")
                target = checked(self.base, rel)
                if target.exists() and checksum(target) != item["sha256"]:
                    raise Conflict(f"恢复目标已存在且内容不同: {rel}")
            _save(db, task_id, record[0], "restoring")
            for rel, item in data["files"].items():
                self.disk.transfer(checked(self.disk.root, item.get("archive_path", rel)),
                                   checked(self.base, rel), item["sha256"])
            _save(db, task_id, record[0], "restored")
            logger.info("媒体已恢复 %s，共 %d 个文件", task_id, len(data["files"]))

    def run(self, *, dry_run=True, limit=None, scheduled_day=None, stop=None):
        if dry_run:
            index = self.folder / "index.sqlite3"
            if not index.is_file():
                return self._run(None, True, limit, stop)
            with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
                return self._run(db, True, limit, stop)
        with _exclusive(self.folder), closing(_open_index(self.folder)) as db:
            if scheduled_day and not db.execute("INSERT OR IGNORE INTO scheduled VALUES(?)",
                                                (scheduled_day,)).rowcount:
                return Counter(already_run=1)
            return self._run(db, False, limit, stop)

    def _run(self, db, dry_run, limit, stop):
        stats = Counter()
        try:
            if dry_run:
                self.disk.check()
            else:
                self.disk.probe()
            records = {tid: (state, data) for tid, state, data in db.execute(
                "SELECT task_id,state,CASE WHEN state='verified' THEN manifest END FROM task_media_archive"
            )} if db else {}
            cutoff = datetime.now() - timedelta(days=self.disk.cfg.keep_days)
            with self.sessions() as session:
                rows = session.execute(select(*FIELDS).order_by(Task.updated_at)).all()
            refs = Counter(Path(p) for r in rows for p in (r.file_path, r.audio_path) if p)
            for row in rows:
                if stop and stop.is_set():
                    break
                if row.status != TaskStatus.COMPLETED or row.updated_at >= cutoff:
                    continue
                state, data = records.get(row.task_id, ("", ""))
                if state in ("cleaned", "restoring"):
                    continue
                try:
                    pending = {}
                    if state == "verified":
                        doc = json.loads(data)
                        if doc["disk_id"] != self.disk.cfg.disk_id:
                            raise Conflict("待清理记录属于其他归档盘")
                        pending = doc["files"]
                    local = self._snapshot(row, refs, cutoff, pending)
                except (Conflict, FileNotFoundError, PermissionError) as exc:
                    stats["skipped"] += 1
                    logger.debug("跳过 %s: %s", row.task_id, exc)
                    continue
                if not dry_run:
                    try:
                        self._archive(db, row, local, pending, stop)
                    except (Conflict, OSError) as exc:
                        # 单个文件被占用、丢失、命名非法时不阻塞后续任务。设备 I/O 异常仍立即停止。
                        self.disk.check()
                        if (not isinstance(exc, (Conflict, FileNotFoundError, PermissionError, FileExistsError))
                                and getattr(exc, "winerror", None) not in (32, 33, 123, 206)):
                            raise
                        stats["conflicts"] += 1
                        logger.warning("归档冲突 %s: %s", row.task_id, exc)
                        continue
                stats["tasks"] += 1
                stats["files"] += len(local)
                stats["bytes"] += sum(v[0] for v in local.values())
                if not dry_run and (stats["tasks"] % 10 == 0 or stats["tasks"] <= 3):
                    logger.info("已归档 %s 累计 %s", row.task_id, dict(stats))
                if limit and stats["tasks"] >= limit:
                    break
        except Offline as exc:
            stats["offline"] += 1
            logger.info("%s，停止本次归档", exc)
        finally:
            logger.info("媒体归档%s统计 %s", "预览" if dry_run else "", dict(stats))
        return stats
