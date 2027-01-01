"""定时任务调度器

间隔任务注册在 TASK_REGISTRY 中。每天定点任务独立计算执行时间，启动时不补跑。
"""

import asyncio
import logging
from typing import Callable, Awaitable

from app.config import settings

logger = logging.getLogger(__name__)

# ── 任务注册表 ──────────────────────────────────────────────
# 格式: (任务名, 执行间隔秒数, 处理函数)
TASK_REGISTRY: list[tuple[str, int, Callable[[], Awaitable[None]]]] = [
    ("stale_cleanup", 20, None),   # 过期任务清理
    ("failure_alert", 600, None),  # 失败任务预警
]


def _load_tasks():
    """延迟导入各任务处理函数，避免循环依赖"""
    from app.tasks.stale_cleanup_task import cleanup_stale_tasks
    from app.tasks.failure_alert_task import check_and_alert

    TASK_REGISTRY[0] = ("stale_cleanup", 20, cleanup_stale_tasks)
    TASK_REGISTRY[1] = ("failure_alert", 600, check_and_alert)


async def _run_task_loop(name: str, interval: float, handler: Callable[[], Awaitable[None]]):
    """单个定时任务的循环执行（启动时立即执行一次）"""
    logger.info(f"[定时任务] {name} 已启动 (间隔{interval}s)")
    # 启动时立即执行一次
    try:
        await handler()
    except Exception as e:
        logger.error(f"[定时任务] {name} 首次执行异常: {type(e).__name__}: {e}", exc_info=True)
    # 进入循环
    while True:
        try:
            await asyncio.sleep(interval)
            await handler()
        except asyncio.CancelledError:
            logger.info(f"[定时任务] {name} 已停止")
            break
        except Exception as e:
            logger.error(f"[定时任务] {name} 异常: {type(e).__name__}: {e}", exc_info=True)


async def _sync_search_jobs():
    from app.services.search_jobs import process_next

    while await asyncio.to_thread(process_next):
        pass


async def start_scheduler(*, production=False):
    """启动所有定时任务"""
    _load_tasks()

    tasks = []
    for name, interval, handler in TASK_REGISTRY:
        if handler is None:
            logger.warning(f"[定时任务] {name} 处理函数未定义，跳过")
            continue
        task = asyncio.create_task(_run_task_loop(name, interval, handler))
        tasks.append(task)

    if production and settings.archive.enabled:
        from app.tasks.archive_task import schedule_archive

        tasks.append(asyncio.create_task(schedule_archive()))
    if settings.search.enabled:
        tasks.append(asyncio.create_task(
            _run_task_loop("search_sync", settings.search.index_poll_seconds, _sync_search_jobs)
        ))
    logger.info(f"[定时任务] 调度器已启动，共 {len(tasks)} 个任务")
    return tasks
