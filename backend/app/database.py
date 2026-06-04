"""数据库连接和会话管理"""

import logging

import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.config import settings
from app.models import Base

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

        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"数据库列迁移失败: {e}")
        # 迁移失败不阻止启动，让后续查询报更明确的错误


def init_db():
    """初始化数据库，自动创建库和表，并迁移新增列"""
    _ensure_database_exists()
    Base.metadata.create_all(bind=engine)
    _ensure_columns_exist()


def get_db() -> Session:
    """获取数据库会话（用于 FastAPI 依赖注入）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
