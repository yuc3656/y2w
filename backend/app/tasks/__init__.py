"""定时任务模块

所有定时任务统一在此目录管理。
新增任务只需在 scheduler.py 的 TASK_REGISTRY 中注册即可。
"""

from app.tasks.scheduler import start_scheduler

__all__ = ["start_scheduler"]
