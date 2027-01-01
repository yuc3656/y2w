"""定时任务模块

所有定时任务统一在此目录管理。
间隔任务注册在 scheduler.py 的 TASK_REGISTRY，定点任务由 start_scheduler 单独启动。
"""

from app.tasks.scheduler import start_scheduler

__all__ = ["start_scheduler"]
