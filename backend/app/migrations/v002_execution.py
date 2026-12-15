"""任务轮次和配额预占。保留历史任务全部列，旧任务从第 1 轮开始。"""
from sqlalchemy import inspect

from app.models import TaskQuota

VERSION = "002_execution"


def upgrade(conn):
    TaskQuota.__table__.create(conn, checkfirst=True)
    if "attempt_no" not in {col["name"] for col in inspect(conn).get_columns("transcribe_task")}:
        conn.exec_driver_sql("ALTER TABLE transcribe_task ADD COLUMN attempt_no INT NOT NULL DEFAULT 1")


def validate(bind):
    inspector = inspect(bind)
    if bind.dialect.name == "mysql":
        for name in ("transcribe_task", "sys_user", "user_quota", "task_quota"):
            if inspector.get_table_options(name).get("mysql_engine", "").lower() != "innodb":
                raise RuntimeError(f"{name} 需要 InnoDB 才能支持任务行锁和原子结算，请先核对表结构")
    ledger = {col["name"]: col for col in inspector.get_columns("task_quota")}
    primary_key = inspector.get_pk_constraint("task_quota")["constrained_columns"]
    if primary_key != ["task_id", "attempt_no"]:
        raise RuntimeError("task_quota 结构不兼容，请检查迁移")
    for column in TaskQuota.__table__.columns:
        actual = ledger.get(column.name)
        if (not actual or actual["nullable"] or actual["type"].python_type != column.type.python_type
                or getattr(actual["type"], "length", 0) < getattr(column.type, "length", 0)):
            raise RuntimeError(f"task_quota.{column.name} 结构不兼容，请检查迁移")
    columns = {col["name"]: col for col in inspector.get_columns("transcribe_task")}
    if "attempt_no" not in columns or (columns["attempt_no"]["nullable"] or columns["attempt_no"]["type"].python_type is not int
          or str(columns["attempt_no"]["default"]).strip("'") != "1"):
        raise RuntimeError("transcribe_task.attempt_no 结构不兼容，请检查迁移")
