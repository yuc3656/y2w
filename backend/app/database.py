"""数据库连接和会话管理"""

import logging

import pymysql
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session

from app.config import settings
from app.models import Base, SearchJob, TaskQuota
from app.models.user import SysUser, SysUserSession, UserType, UserStatus

logger = logging.getLogger(__name__)


def _ensure_database_exists():
    """如果数据库不存在则自动创建"""
    db_conf = settings.database
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            charset="utf8mb4",
        )
        cursor = conn.cursor()
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{db_conf.database}` "
            f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        conn.commit()
        cursor.close()
        conn.close()
        logger.info(f"数据库 '{db_conf.database}' 已就绪")
    except Exception as e:
        logger.error(f"创建数据库失败: {e}")
        raise


engine = create_engine(
    settings.database.url,
    pool_size=settings.database.pool_size,
    max_overflow=settings.database.max_overflow,
    pool_recycle=3600,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _ensure_columns_exist():
    """检查并补充缺失的表列（简易迁移）"""
    db_conf = settings.database
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()

        # 查询 transcribe_task 表已有列
        cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (db_conf.database, "transcribe_task"),
        )
        existing = {row[0] for row in cursor.fetchall()}

        # SQLAlchemy Enum 使用 Python 枚举的 .name（大写）作为 MySQL ENUM 值
        # 需要确保存在的列定义: (列名, ALTER SQL)
        migrations = [
            (
                "task_type",
                "ALTER TABLE `transcribe_task` ADD COLUMN `task_type` "
                "ENUM('UPLOAD','URL') NOT NULL DEFAULT 'UPLOAD' "
                "COMMENT '任务类型: upload/url' AFTER `task_id`",
            ),
            (
                "source_url",
                "ALTER TABLE `transcribe_task` ADD COLUMN `source_url` "
                "VARCHAR(1024) DEFAULT NULL COMMENT 'URL来源地址' AFTER `task_type`",
            ),
            (
                "smart_title",
                "ALTER TABLE `transcribe_task` ADD COLUMN `smart_title` "
                "VARCHAR(256) DEFAULT NULL COMMENT 'AI生成的智能标题' AFTER `source_url`",
            ),
            (
                "user_no",
                "ALTER TABLE `transcribe_task` ADD COLUMN `user_no` "
                "INT DEFAULT NULL COMMENT '客户编号，关联sys_user' AFTER `id`",
            ),
            (
                "oss_key",
                "ALTER TABLE `transcribe_task` ADD COLUMN `oss_key` "
                "VARCHAR(512) DEFAULT NULL COMMENT 'OSS对象存储key（OSS直传模式）' AFTER `file_path`",
            ),
            (
                "alerted",
                "ALTER TABLE `transcribe_task` ADD COLUMN `alerted` "
                "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已发送失败预警邮件' AFTER `error_message`",
            ),
            (
                "use_oss",
                "ALTER TABLE `transcribe_task` ADD COLUMN `use_oss` "
                "TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否使用OSS直传加速' AFTER `asr_model`",
            ),
            (
                "upload_received_bytes",
                "ALTER TABLE `transcribe_task` ADD COLUMN `upload_received_bytes` "
                "BIGINT NOT NULL DEFAULT 0 COMMENT '最近一次观察到的上传字节数' AFTER `file_size`",
            ),
        ]

        for col_name, alter_sql in migrations:
            if col_name not in existing:
                logger.info(f"Migrating: adding column `{col_name}` to `transcribe_task`")
                cursor.execute(alter_sql)
                conn.commit()
                logger.info(f"Column `{col_name}` added successfully")

        # 修复已存在但 ENUM 值大小写错误的 task_type 列
        if "task_type" in existing:
            cursor.execute(
                "SELECT COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
                (db_conf.database, "transcribe_task", "task_type"),
            )
            row = cursor.fetchone()
            if row and "upload" in str(row[0]).lower() and "UPLOAD" not in str(row[0]):
                logger.info("Fixing task_type ENUM case: lowercase -> uppercase")
                cursor.execute(
                    "ALTER TABLE `transcribe_task` MODIFY COLUMN `task_type` "
                    "ENUM('UPLOAD','URL') NOT NULL DEFAULT 'UPLOAD' "
                    "COMMENT '任务类型: upload/url'"
                )
                conn.commit()
                logger.info("task_type ENUM case fixed")

        # 确保 status ENUM 包含 UPLOADING 和 QUEUED 值
        if "status" in existing:
            cursor.execute(
                "SELECT COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
                (db_conf.database, "transcribe_task", "status"),
            )
            row = cursor.fetchone()
            enum_def = str(row[0]) if row else ""
            enum_upper = enum_def.upper()
            needs_update = "UPLOADING" not in enum_upper or "QUEUED" not in enum_upper
            if needs_update:
                logger.info("Adding UPLOADING/QUEUED to status ENUM")
                # 根据当前 ENUM 大小写风格选择新定义
                if "PENDING" in enum_def:  # 大写风格
                    new_enum = "ENUM('UPLOADING','PENDING','QUEUED','PROCESSING','COMPLETED','FAILED')"
                    default_val = "'PENDING'"
                else:  # 小写风格
                    new_enum = "ENUM('uploading','pending','queued','processing','completed','failed')"
                    default_val = "'pending'"
                cursor.execute(
                    f"ALTER TABLE `transcribe_task` MODIFY COLUMN `status` "
                    f"{new_enum} NOT NULL DEFAULT {default_val} "
                    f"COMMENT '任务状态'"
                )
                conn.commit()
                logger.info(f"status ENUM updated: {new_enum}")

        cursor.close()
        conn.close()

        # sys_user 表列迁移
        _migrate_sys_user_columns(db_conf)
        # user_quota 表列迁移
        _migrate_user_quota_columns(db_conf)
        # doc_bookmark 唯一约束迁移
        _migrate_bookmark_unique(db_conf)
        # task_note 正文类型迁移
        _migrate_task_note_content(db_conf)
        # task_note 多笔记迁移（移除唯一约束 + 添加 sort_order）
        _migrate_task_note_multi(db_conf)
        # default_asr_model 迁移到 user_config
        _migrate_default_asr_to_config(db_conf)
    except Exception as e:
        logger.error(f"数据库列迁移失败: {e}")
        # 迁移失败不阻止启动，让后续查询报更明确的错误


def _migrate_sys_user_columns(db_conf):
    """检查并补充 sys_user 表中的缺失列"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (db_conf.database, "sys_user"),
        )
        existing = {row[0] for row in cursor.fetchall()}

        migrations = [
            (
                "phone",
                "ALTER TABLE `sys_user` ADD COLUMN `phone` "
                "VARCHAR(20) DEFAULT NULL COMMENT '手机号' AFTER `updated_at`",
            ),
            (
                "phone_verified",
                "ALTER TABLE `sys_user` ADD COLUMN `phone_verified` "
                "TINYINT(1) DEFAULT 0 COMMENT '手机号是否已验证' AFTER `phone`",
            ),
            (
                "default_asr_model",
                "ALTER TABLE `sys_user` ADD COLUMN `default_asr_model` "
                "VARCHAR(64) DEFAULT NULL COMMENT '默认ASR模型' AFTER `phone_verified`",
            ),
        ]

        for col_name, alter_sql in migrations:
            if col_name not in existing:
                logger.info(f"Migrating: adding column `{col_name}` to `sys_user`")
                cursor.execute(alter_sql)
                conn.commit()
                logger.info(f"Column `{col_name}` added successfully")

        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"sys_user 列迁移失败: {e}")


def _migrate_user_quota_columns(db_conf):
    """检查并补充 user_quota 表中的缺失列"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
            (db_conf.database, "user_quota"),
        )
        existing = {row[0] for row in cursor.fetchall()}

        migrations = [
            (
                "limit_manually_set",
                "ALTER TABLE `user_quota` ADD COLUMN `limit_manually_set` "
                "TINYINT(1) DEFAULT 0 COMMENT '是否管理员手动设置限额' AFTER `unlimited`",
            ),
        ]

        for col_name, alter_sql in migrations:
            if col_name not in existing:
                logger.info(f"Migrating: adding column `{col_name}` to `user_quota`")
                cursor.execute(alter_sql)
                conn.commit()
                logger.info(f"Column `{col_name}` added successfully")

        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"user_quota 列迁移失败: {e}")


def _migrate_bookmark_unique(db_conf):
    """为 doc_bookmark 表添加 UNIQUE(user_no, library_id) 约束"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()
        cursor.execute(
            "SELECT CONSTRAINT_NAME FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'doc_bookmark' AND CONSTRAINT_TYPE = 'UNIQUE'",
            (db_conf.database,),
        )
        if not cursor.fetchone():
            logger.info("Migrating: adding UNIQUE constraint to doc_bookmark")
            cursor.execute(
                "ALTER TABLE `doc_bookmark` ADD CONSTRAINT `uq_bookmark_user_lib` "
                "UNIQUE (`user_no`, `library_id`)"
            )
            conn.commit()
            logger.info("UNIQUE constraint added to doc_bookmark")
        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"doc_bookmark 唯一约束迁移失败: {e}")


def _migrate_default_asr_to_config(db_conf):
    """将 sys_user.default_asr_model 迁移到 user_config 表"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()

        # 检查 user_config 表是否存在
        cursor.execute(
            "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'user_config'",
            (db_conf.database,),
        )
        if not cursor.fetchone()[0]:
            cursor.close()
            conn.close()
            return

        # 检查 user_config 中是否已有 default_asr_model 配置
        cursor.execute(
            "SELECT COUNT(*) FROM user_config WHERE config_key = 'default_asr_model'"
        )
        if cursor.fetchone()[0] > 0:
            cursor.close()
            conn.close()
            return

        # 从 sys_user 迁移 default_asr_model 到 user_config
        cursor.execute(
            "SELECT user_no, default_asr_model FROM sys_user "
            "WHERE default_asr_model IS NOT NULL"
        )
        rows = cursor.fetchall()
        migrated = 0
        for user_no, asr_model in rows:
            cursor.execute(
                "INSERT IGNORE INTO user_config (user_no, config_key, config_value) "
                "VALUES (%s, 'default_asr_model', %s)",
                (user_no, asr_model),
            )
            migrated += 1
        conn.commit()
        if migrated:
            logger.info(f"已迁移 {migrated} 条 default_asr_model 到 user_config 表")
        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"default_asr_model 迁移失败: {e}")


def _migrate_task_note_content(db_conf):
    """确保任务笔记正文使用 MEDIUMTEXT（业务层仍限制为 1 MiB）。"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()
        cursor.execute(
            "SELECT DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'task_note' AND COLUMN_NAME = 'content'",
            (db_conf.database,),
        )
        row = cursor.fetchone()
        if row and str(row[0]).lower() != "mediumtext":
            logger.info("Migrating: changing task_note.content to MEDIUMTEXT")
            cursor.execute(
                "ALTER TABLE `task_note` MODIFY COLUMN `content` MEDIUMTEXT NOT NULL "
                "COMMENT 'Markdown原文'"
            )
            conn.commit()
            logger.info("task_note.content changed to MEDIUMTEXT")
        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"task_note 正文类型迁移失败: {e}")


def _init_top_account():
    """初始化 TOP 账号，如不存在则创建"""
    from app.services.auth_utils import hash_password

    db = SessionLocal()
    try:
        top_user = db.query(SysUser).filter(SysUser.user_type == UserType.TOP).first()
        if top_user:
            logger.info(f"TOP 账号已存在: user_no={top_user.user_no}")
            return

        # 获取下一个 user_no
        max_no = db.query(SysUser.user_no).order_by(SysUser.user_no.desc()).first()
        user_no = (max_no[0] + 1) if max_no and max_no[0] else 10001

        from app.config import settings as _settings
        top_cfg = _settings.top_account
        top_user = SysUser(
            user_no=user_no,
            username=top_cfg.username,
            display_name="TOP",
            password_hash=hash_password(top_cfg.password),
            user_type=UserType.TOP,
            status=UserStatus.ACTIVE,
        )
        db.add(top_user)
        db.commit()
        logger.info(f"TOP 账号已创建: user_no={user_no}, username={top_cfg.username}")
    except Exception as e:
        logger.error(f"初始化 TOP 账号失败: {e}")
        db.rollback()
    finally:
        db.close()


def _migrate_legacy_tasks():
    """历史数据迁移：将无 user_no 的任务归属 TOP 用户"""
    db = SessionLocal()
    try:
        top_user = db.query(SysUser).filter(SysUser.user_type == UserType.TOP).first()
        if not top_user:
            return

        # 检查 transcribe_task 表是否存在
        result = db.execute(text(
            "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'transcribe_task' AND COLUMN_NAME = 'user_no'"
        ))
        if result.scalar() == 0:
            return

        # 更新所有 user_no 为 NULL 的任务
        db.execute(text(
            "UPDATE `transcribe_task` SET `user_no` = :user_no WHERE `user_no` IS NULL"
        ), {"user_no": top_user.user_no})
        db.commit()
        logger.info("历史任务数据已迁移至 TOP 用户")
    except Exception as e:
        logger.error(f"历史数据迁移失败: {e}")
        db.rollback()
    finally:
        db.close()


def _migrate_task_note_multi(db_conf):
    """task_note 多笔记迁移：移除 task_id 唯一约束，添加 sort_order 列"""
    try:
        conn = pymysql.connect(
            host=db_conf.host,
            port=db_conf.port,
            user=db_conf.username,
            password=db_conf.password,
            database=db_conf.database,
            charset="utf8mb4",
        )
        cursor = conn.cursor()

        # 1. 移除 task_id 唯一约束（如果存在）
        cursor.execute(
            "SELECT CONSTRAINT_NAME FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'task_note' AND CONSTRAINT_TYPE = 'UNIQUE'",
            (db_conf.database,),
        )
        row = cursor.fetchone()
        if row:
            constraint_name = row[0]
            logger.info(f"Migrating: dropping UNIQUE constraint `{constraint_name}` from task_note")
            cursor.execute(f"ALTER TABLE `task_note` DROP INDEX `{constraint_name}`")
            conn.commit()
            logger.info(f"UNIQUE constraint `{constraint_name}` dropped from task_note")

            # 添加普通索引以保持 task_id 查询性能
            cursor.execute(
                "SELECT INDEX_NAME FROM INFORMATION_SCHEMA.STATISTICS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'task_note' AND COLUMN_NAME = 'task_id' AND INDEX_NAME = 'idx_task_note_task_id'",
                (db_conf.database,),
            )
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE `task_note` ADD INDEX `idx_task_note_task_id` (`task_id`)")
                conn.commit()
                logger.info("Index idx_task_note_task_id added to task_note")

        # 2. 添加 sort_order 列（如果不存在）
        cursor.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'task_note' AND COLUMN_NAME = 'sort_order'",
            (db_conf.database,),
        )
        if not cursor.fetchone():
            logger.info("Migrating: adding sort_order column to task_note")
            cursor.execute(
                "ALTER TABLE `task_note` ADD COLUMN `sort_order` "
                "INT NOT NULL DEFAULT 0 COMMENT '默认排序权重（文档所有者设定）' AFTER `version`"
            )
            conn.commit()
            logger.info("sort_order column added to task_note")

        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"task_note 多笔记迁移失败: {e}")


def ensure_task_execution_schema(bind):
    """仅追加结构。MySQL DDL 隐式提交，中途退出后可重复运行。"""
    TaskQuota.__table__.create(bind, checkfirst=True)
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
    if "attempt_no" not in columns:
        with bind.begin() as conn:
            conn.execute(text("ALTER TABLE transcribe_task ADD COLUMN attempt_no INT NOT NULL DEFAULT 1"))
        logger.info("已添加 transcribe_task.attempt_no，历史任务保留为第 1 轮")
    elif (columns["attempt_no"]["nullable"] or columns["attempt_no"]["type"].python_type is not int
          or str(columns["attempt_no"]["default"]).strip("'") != "1"):
        raise RuntimeError("transcribe_task.attempt_no 结构不兼容，请检查迁移")


def ensure_search_job_schema(bind):
    """索引入队依赖复合主键和事务。发现同名旧表时只报错，不尝试转换数据。"""
    SearchJob.__table__.create(bind, checkfirst=True)
    inspector = inspect(bind)
    name = SearchJob.__tablename__
    columns = {c["name"] for c in inspector.get_columns(name)}
    if (not set(SearchJob.__table__.columns.keys()) <= columns
            or inspector.get_pk_constraint(name)["constrained_columns"] != ["kind", "target"]):
        raise RuntimeError("search_job 结构不兼容，请核对索引队列表")
    if bind.dialect.name == "mysql" and inspector.get_table_options(name).get("mysql_engine", "").lower() != "innodb":
        raise RuntimeError("search_job 需要 InnoDB 才能与业务数据一起提交")


def init_db():
    """初始化数据库，自动创建库和表，并迁移新增列"""
    _ensure_database_exists()
    Base.metadata.create_all(bind=engine)
    ensure_task_execution_schema(engine)
    ensure_search_job_schema(engine)
    _ensure_columns_exist()
    _init_top_account()
    _migrate_legacy_tasks()


def get_db() -> Session:
    """获取数据库会话（用于 FastAPI 依赖注入）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
