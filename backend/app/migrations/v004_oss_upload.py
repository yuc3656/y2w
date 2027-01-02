"""Keep the upload session bound to the task across a page or service restart."""
from sqlalchemy import Integer, String, inspect

VERSION = "004_oss_upload"


def upgrade(conn):
    existing = {c["name"] for c in inspect(conn).get_columns("transcribe_task")}
    if "oss_upload_id" not in existing:
        conn.exec_driver_sql("ALTER TABLE transcribe_task ADD COLUMN oss_upload_id VARCHAR(256) NULL")
    if "oss_part_size" not in existing:
        conn.exec_driver_sql("ALTER TABLE transcribe_task ADD COLUMN oss_part_size INTEGER NULL")


def validate(bind):
    cols = {c["name"]: c for c in inspect(bind).get_columns("transcribe_task")}
    for name, kind in (("oss_upload_id", String), ("oss_part_size", Integer)):
        col = cols.get(name)
        if not col or not col["nullable"] or not isinstance(col["type"], kind):
            raise RuntimeError(f"transcribe_task.{name} 结构不兼容")
    if (cols["oss_upload_id"]["type"].length or 0) < 256:
        raise RuntimeError("OSS 上传标识列长度不足")
