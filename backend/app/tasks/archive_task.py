"""仅在本地时间指定小时的第 0 分钟触发，不补跑，不设置系统唤醒。"""
import asyncio
import logging
import threading
from datetime import datetime

from app.config import settings
from app.services.media_archive import MediaArchive

logger = logging.getLogger(__name__)


async def schedule_archive():
    hour = settings.archive.hour
    logger.info("[定时任务] 历史媒体归档已启用，每天 %02d:00，保留 %s 天，目标 %s",
                hour, settings.archive.keep_days, settings.archive.root)
    last_day = None
    stop = threading.Event()
    try:
        while True:
            now = datetime.now()
            if now.hour == hour and now.minute == 0 and now.date() != last_day:
                last_day = now.date()
                try:
                    await asyncio.to_thread(_run, last_day.isoformat(), stop)
                except Exception:
                    logger.exception("[定时任务] 媒体归档中止，下一次按原定时间运行")
            await asyncio.sleep(20)
    finally:
        stop.set()


def _run(day, stop):
    MediaArchive().run(dry_run=False, scheduled_day=day, stop=stop)
