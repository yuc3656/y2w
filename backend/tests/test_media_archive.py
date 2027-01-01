import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import ArchiveConfig, StorageConfig
from app.models.task import TaskStatus, TranscribeTask
from app.services.archive_files import Conflict
from app.services.media_archive import MediaArchive, _exclusive
from app.tasks import archive_task, scheduler


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.local = root / "data"
        self.local.mkdir()
        self.external = root / "external"
        cfg = ArchiveConfig(root=str(self.external), reserve_mb=0)
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        TranscribeTask.__table__.create(engine)
        self.sessions = sessionmaker(engine)
        self.archive = MediaArchive(cfg, StorageConfig(base_path=str(self.local)), self.sessions)
        self.disk = self.archive.disk
        cfg.disk_id = self.disk.initialize()
        self.tid = "y2w_" + "a" * 16
        self.src = self.local / "uploads" / self.tid / "no_extension"
        self.wav = self.local / "audio" / self.tid / "audio.wav"
        self.chunk = self.wav.parent / "chunks" / "chunk_001.wav"
        self.files = [self.src, self.wav, self.chunk]
        self.text = self.local / "results" / self.tid / "transcript.txt"
        self.old = datetime.now() - timedelta(days=10)
        for p in [*self.files, self.text]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(p.name.encode())
            os.utime(p, (self.old.timestamp(), self.old.timestamp()))
        with self.sessions.begin() as db:
            db.add(TranscribeTask(id=1, task_id=self.tid, status=TaskStatus.COMPLETED,
                                  updated_at=self.old, file_path=str(self.src), audio_path=str(self.wav),
                                  original_filename="test", result_path=str(self.text.parent)))

    def execute(self, **kwargs):
        return self.archive.run(dry_run=False, **kwargs)

    def target(self, path):
        return self.external / path.relative_to(self.local)

    def test_preview_archive_replay_restore_and_retention(self):
        self.assertEqual(self.archive.run()["files"], 3)
        self.assertFalse(self.archive.folder.exists())
        self.assertFalse(self.target(self.src).exists())
        self.assertEqual(self.execute()["files"], 3)
        self.assertTrue(self.text.exists())
        manifest = json.loads((self.external / "manifests" / (self.tid + ".json")).read_text())
        for path in self.files:
            self.assertEqual(self.target(path).read_bytes(), path.name.encode())
            self.assertFalse(path.exists())
            self.assertIn(path.relative_to(self.local).as_posix(), manifest["files"])
        self.assertEqual(self.execute()["tasks"], 0)
        self.archive.restore(self.tid)
        self.assertTrue(all(p.read_bytes() == p.name.encode() for p in self.files))
        self.assertEqual(self.execute()["tasks"], 0)
        with self.sessions.begin() as db:
            db.delete(db.get(TranscribeTask, 1))
        self.assertTrue(self.target(self.chunk).exists())

    def test_corrupt_restore_and_no_overwrite(self):
        self.execute()
        self.src.write_bytes(b"new file")
        with self.assertRaises(Conflict):
            self.archive.restore(self.tid)
        self.assertEqual(self.src.read_bytes(), b"new file")
        self.src.unlink()
        self.target(self.wav).write_bytes(b"corrupt")
        with self.assertRaises(Conflict):
            self.archive.restore(self.tid)
        self.assertFalse(self.wav.exists())

    def test_wrong_disk_skip_entire_day(self):
        marker = self.external / ".archive-id"
        marker.write_bytes(b"wrong")
        with patch.object(self.archive, "sessions", side_effect=AssertionError):
            self.assertEqual(self.execute(scheduled_day="2026-01-01")["offline"], 1)
            marker.write_bytes(self.disk.cfg.disk_id.encode())
            self.assertEqual(self.execute(scheduled_day="2026-01-01")["already_run"], 1)
        self.assertEqual(self.execute(scheduled_day="2026-01-02")["tasks"], 1)

    def test_offline_does_not_create_root(self):
        (self.external / ".archive-id").unlink()
        self.external.rmdir()
        self.assertEqual(self.execute()["offline"], 1)
        self.assertFalse(self.external.exists())

    def test_disconnect_before_cleanup(self):
        original = self.archive._confirm

        def disconnect(*args):
            original(*args)
            (self.external / ".archive-id").unlink()

        with patch.object(self.archive, "_confirm", disconnect):
            self.assertEqual(self.execute()["offline"], 1)
        self.assertTrue(all(p.exists() for p in self.files))

    def test_cleanup_interrupted_after_first_file(self):
        unlink = Path.unlink

        def interrupt(path, *args, **kwargs):
            if path == self.wav:
                raise OSError("模拟中断")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", interrupt):
            with self.assertRaises(OSError):
                self.execute()
        self.assertFalse(self.src.exists())
        self.assertTrue(self.wav.exists())
        self.assertEqual(self.execute()["files"], 2)
        self.assertTrue(all(not p.exists() for p in self.files))

    def test_checksum_and_target_conflict(self):
        with patch("app.services.archive_files.checksum", return_value="bad"):
            self.assertEqual(self.execute()["conflicts"], 1)
        self.assertFalse(self.target(self.src).exists())
        self.target(self.wav).parent.mkdir(parents=True)
        self.target(self.wav).write_bytes(b"collision")
        self.assertEqual(self.execute()["conflicts"], 1)
        self.assertTrue(all(p.exists() for p in self.files))
        self.assertEqual(self.target(self.wav).read_bytes(), b"collision")

    def test_no_space_and_concurrent_run(self):
        with _exclusive(self.archive.folder):
            with self.assertRaises(RuntimeError):
                self.execute()
        self.disk.cfg.reserve_mb = 10**12
        with self.assertRaises(OSError):
            self.execute()
        self.assertTrue(all(p.exists() for p in self.files))

    def test_skip_recent_missing_failed_and_shared(self):
        with self.sessions.begin() as db:
            task = db.get(TranscribeTask, 1)
            task.updated_at = datetime.now()
        self.assertEqual(self.execute()["tasks"], 0)
        with self.sessions.begin() as db:
            task = db.get(TranscribeTask, 1)
            task.status = TaskStatus.FAILED
            task.updated_at = self.old
        self.assertEqual(self.execute()["tasks"], 0)
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"status": TaskStatus.COMPLETED, "updated_at": self.old})
            db.add(TranscribeTask(id=2, task_id="other", original_filename="test", file_path=str(self.src)))
        self.assertEqual(self.execute()["skipped"], 1)
        with self.sessions.begin() as db:
            db.delete(db.get(TranscribeTask, 2))
        os.utime(self.chunk)
        self.assertEqual(self.execute()["skipped"], 1)
        self.chunk.unlink()
        self.wav.unlink()
        self.assertEqual(self.execute()["skipped"], 1)
        self.assertTrue(self.src.exists())

    def test_db_change_during_copy(self):
        original = self.disk.manifest

        def change(*args):
            original(*args)
            with self.sessions.begin() as db:
                db.get(TranscribeTask, 1).attempt_no = 2

        with patch.object(self.disk, "manifest", change):
            self.assertEqual(self.execute()["conflicts"], 1)
        self.assertTrue(all(p.exists() for p in self.files))

    def test_no_delete_on_index_failure(self):
        with patch("app.services.media_archive._save", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                self.execute()
        self.assertTrue(all(p.exists() for p in self.files))
        self.assertEqual(self.execute()["tasks"], 1)

    def test_reject_unowned_and_outside_paths(self):
        for path in [self.text, self.src.parent.parent / "other" / self.src.name,
                     self.local / "uploads" / self.tid / ".." / "elsewhere"]:
            with self.sessions.begin() as db:
                db.query(TranscribeTask).update({"file_path": str(path), "updated_at": self.old})
            self.assertEqual(self.execute()["skipped"], 1)
        self.assertTrue(self.text.is_file())
        self.assertTrue(self.wav.is_file())

    def test_legacy_upload_and_versioned_audio(self):
        renamed = self.local / "uploads" / "2026/11/02" / (self.tid + "_original.mp4")
        renamed.parent.mkdir(parents=True)
        self.src.rename(renamed)
        attempt = self.wav.parent / "attempt-2" / self.wav.name
        attempt.parent.mkdir()
        self.wav.rename(attempt)
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"file_path": str(renamed), "audio_path": str(attempt),
                                             "attempt_no": 2, "updated_at": self.old})
        self.assertEqual(self.execute()["files"], 2)
        self.assertTrue(self.target(renamed).is_file())
        self.assertTrue(self.target(attempt).is_file())
        self.assertTrue(self.chunk.exists())

    @unittest.skipUnless(os.name == "nt", "NTFS 备用流")
    def test_stream_round_trip(self):
        stream = self.wav.with_name("title:audio.wav")
        stream.write_bytes(b"wave")
        os.utime(stream, (self.old.timestamp(), self.old.timestamp()))
        with self.sessions.begin() as db:
            db.query(TranscribeTask).update({"audio_path": str(stream), "updated_at": self.old})
        self.assertEqual(self.execute()["files"], 3)
        self.assertFalse(stream.exists())
        self.assertTrue(self.wav.is_file())
        self.assertEqual(next(self.external.rglob("stream-*.wav")).read_bytes(), b"wave")
        self.archive.restore(self.tid)
        self.assertEqual(stream.read_bytes(), b"wave")


class ScheduleTests(unittest.IsolatedAsyncioTestCase):
    async def test_schedule_production_only(self):
        with (patch.object(scheduler, "TASK_REGISTRY", []),
              patch.object(scheduler, "_load_tasks"),
              patch.object(scheduler.settings.search, "enabled", False),
              patch.object(scheduler.settings.archive, "enabled", True)):
            self.assertEqual(await scheduler.start_scheduler(), [])
            tasks = await scheduler.start_scheduler(production=True)
            self.assertEqual(len(tasks), 1)
            tasks[0].cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with patch.object(scheduler.settings.archive, "enabled", False):
                self.assertEqual(await scheduler.start_scheduler(production=True), [])

    async def test_wall_time_once_skip_missed(self):
        times = [datetime(2026, 1, day, h, m) for day, h, m in
                 [(1, 3, 59), (1, 4, 0), (1, 4, 0), (2, 8, 0), (3, 4, 0)]]
        with (patch.object(archive_task, "datetime") as clock,
              patch.object(archive_task.settings.archive, "hour", 4),
              patch.object(asyncio, "sleep", side_effect=[None] * 4 + [asyncio.CancelledError]),
              patch.object(archive_task, "_run") as run):
            clock.now.side_effect = times
            with self.assertRaises(asyncio.CancelledError):
                await archive_task.schedule_archive()
            self.assertEqual([c.args[0] for c in run.call_args_list], ["2026-01-01", "2026-01-03"])
