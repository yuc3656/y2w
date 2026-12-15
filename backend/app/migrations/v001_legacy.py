"""旧库基线。仅补原有迁移支持的缺项，无法安全转换的定义停止并交由管理员核对。"""
from sqlalchemy import inspect

from app.models import Base, SearchJob, TaskQuota

VERSION = "001_legacy"
COLUMNS = {
    "transcribe_task": {
        "task_type": "ENUM('UPLOAD','URL') NOT NULL DEFAULT 'UPLOAD' COMMENT '任务类型: upload/url' AFTER `task_id`",
        "source_url": "VARCHAR(1024) DEFAULT NULL COMMENT 'URL来源地址' AFTER `task_type`",
        "smart_title": "VARCHAR(256) DEFAULT NULL COMMENT 'AI生成的智能标题' AFTER `source_url`",
        "user_no": "INT DEFAULT NULL COMMENT '客户编号，关联sys_user' AFTER `id`",
        "oss_key": "VARCHAR(512) DEFAULT NULL COMMENT 'OSS对象存储key（OSS直传模式）' AFTER `file_path`",
        "alerted": "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已发送失败预警邮件' AFTER `error_message`",
        "use_oss": "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否使用OSS直传加速' AFTER `asr_model`",
        "upload_received_bytes": "BIGINT NOT NULL DEFAULT 0 COMMENT '最近一次观察到的上传字节数' AFTER `file_size`",
    },
    "sys_user": {
        "phone": "VARCHAR(20) DEFAULT NULL COMMENT '手机号' AFTER `updated_at`",
        "phone_verified": "TINYINT(1) DEFAULT 0 COMMENT '手机号是否已验证' AFTER `phone`",
        "default_asr_model": "VARCHAR(64) DEFAULT NULL COMMENT '默认ASR模型' AFTER `phone_verified`",
    },
    "user_quota": {
        "limit_manually_set": "TINYINT(1) DEFAULT 0 COMMENT '是否管理员手动设置限额' AFTER `unlimited`",
    },
    "task_note": {
        "sort_order": "INT NOT NULL DEFAULT 0 COMMENT '默认排序权重（文档所有者设定）' AFTER `version`",
    },
}
STATUSES = ("UPLOADING", "PENDING", "QUEUED", "PROCESSING", "COMPLETED", "FAILED")


def _unique(inspector, table, columns):
    return [idx for idx in inspector.get_indexes(table)
            if idx["unique"] and idx["column_names"] == columns]


def _enums(conn):
    types = {c["name"]: c["type"] for c in inspect(conn).get_columns("transcribe_task")}
    for name, wanted, default in (("task_type", ("UPLOAD", "URL"), "UPLOAD"),
                                  ("status", STATUSES, "PENDING")):
        values = getattr(types[name], "enums", ())
        if set(values) == set(wanted):
            continue
        if not values or not {v.upper() for v in values} <= set(wanted) or len(set(v.upper() for v in values)) != len(values):
            raise RuntimeError(f"未知的 transcribe_task.{name} 枚举，拒绝覆盖")
        options = ",".join(f"'{value}'" for value in wanted)
        conn.exec_driver_sql(
            f"ALTER TABLE transcribe_task MODIFY COLUMN {name} ENUM({options}) NOT NULL DEFAULT '{default}'"
        )


def upgrade(conn):
    # 后续两步分别管理预占和索引队列表。先确保其他业务表存在。
    tables = [t for t in Base.metadata.sorted_tables if t not in (TaskQuota.__table__, SearchJob.__table__)]
    Base.metadata.create_all(conn, tables=tables)
    inspector = inspect(conn)
    for table, specs in COLUMNS.items():
        existing = {col["name"] for col in inspector.get_columns(table)}
        for column, ddl in specs.items():
            if column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {ddl}")
    _enums(conn)
    if not _unique(inspector, "doc_bookmark", ["user_no", "library_id"]):
        conn.exec_driver_sql("ALTER TABLE doc_bookmark ADD UNIQUE uq_bookmark_user_lib (user_no, library_id)")

    content = next(c for c in inspector.get_columns("task_note") if c["name"] == "content")
    if str(content["type"]).upper() in ("TEXT", "TINYTEXT"):
        conn.exec_driver_sql("ALTER TABLE task_note MODIFY COLUMN content MEDIUMTEXT NOT NULL COMMENT 'Markdown原文'")
    # 先建立普通索引，旧版的单任务唯一约束可能同时是外键依赖的索引。
    legacy = _unique(inspector, "task_note", ["task_id"])
    if legacy and not any(not i["unique"] and i["column_names"] == ["task_id"]
                          for i in inspector.get_indexes("task_note")):
        conn.exec_driver_sql("ALTER TABLE task_note ADD INDEX idx_task_note_task_id (task_id)")
    for idx in legacy:
        name = conn.dialect.identifier_preparer.quote_identifier(idx["name"])
        conn.exec_driver_sql(f"ALTER TABLE task_note DROP INDEX {name}")

    # 保持原策略，已有该项设置的库不再导入旧列，避免复活用户已清除的偏好。
    if not conn.exec_driver_sql("SELECT 1 FROM user_config WHERE config_key='default_asr_model' LIMIT 1").first():
        conn.exec_driver_sql(
            "INSERT INTO user_config (user_no, config_key, config_value) "
            "SELECT user_no, 'default_asr_model', default_asr_model FROM sys_user "
            "WHERE default_asr_model IS NOT NULL"
        )


def validate(conn):
    inspector = inspect(conn)
    for table, specs in COLUMNS.items():
        columns = {col["name"]: col["type"] for col in inspector.get_columns(table)}
        if not specs.keys() <= columns.keys():
            raise RuntimeError(f"{table} 缺少基线列")
        if table == "task_note" and str(columns["content"]).upper() not in ("MEDIUMTEXT", "LONGTEXT"):
            raise RuntimeError("笔记正文列类型不兼容")
        if table == "transcribe_task":
            for name, values in (("task_type", ("UPLOAD", "URL")), ("status", STATUSES)):
                if not set(values) <= set(getattr(columns[name], "enums", ())):
                    raise RuntimeError(f"transcribe_task.{name} 枚举不兼容")
    if _unique(inspector, "task_note", ["task_id"]):
        raise RuntimeError("笔记唯一索引尚未完成迁移")
    if not _unique(inspector, "doc_bookmark", ["user_no", "library_id"]):
        raise RuntimeError("收藏唯一索引缺失")
