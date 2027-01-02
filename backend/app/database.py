"""数据库连接和会话管理"""

import logging

import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.config import settings
from app.migrations import migrate, v002_execution, v003_search
from app.models.user import SysUser, UserType, UserStatus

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


def _init_top_account():
    """初始化 TOP 账号，如不存在则创建"""
    from app.services.auth_utils import hash_password

    db = SessionLocal()
    try:
        top_user = db.query(SysUser).filter(SysUser.user_type == UserType.TOP).first()
        if top_user:
            logger.info(f"TOP 账号已存在: user_no={top_user.user_no}")
            return

        username = settings.top_account.username.strip()
        password = settings.top_account.password
        if (
            not username or len(username) > 64 or username == "your_top_username"
            or username.startswith("${") or password.startswith("${")
            or password == "your_top_password" or len(password.strip()) < 12
            or len(password.encode("utf-8")) > 72
        ):
            raise RuntimeError("首次创建管理员前请设置有效的 Y2W_TOP_USERNAME 和 Y2W_TOP_PASSWORD")

        # 获取下一个 user_no
        max_no = db.query(SysUser.user_no).order_by(SysUser.user_no.desc()).first()
        user_no = (max_no[0] + 1) if max_no and max_no[0] else 10001

        top_user = SysUser(
            user_no=user_no,
            username=username,
            display_name="TOP",
            password_hash=hash_password(password),
            user_type=UserType.TOP,
            status=UserStatus.ACTIVE,
        )
        db.add(top_user)
        db.commit()
        logger.info(f"TOP 账号已创建: user_no={user_no}")
    except Exception as e:
        logger.error("初始化 TOP 账号失败 (%s)", type(e).__name__)
        db.rollback()
        raise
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
        raise
    finally:
        db.close()


def ensure_task_execution_schema(bind):
    """保留单独升级轮次表的入口，支持 SQLite 隔离测试。"""
    with bind.begin() as conn:
        v002_execution.upgrade(conn)
        v002_execution.validate(conn)


def ensure_search_job_schema(bind):
    with bind.begin() as conn:
        v003_search.upgrade(conn)
        v003_search.validate(conn)


def _preserve_library_privacy(engine):
    """旧版曾对未通过的公开申请隐藏正文。切换到单一可见性开关前保持这些文档私有。

    兼容旧发布包和已有数据库，保留历史记录与旧列。重复启动无需再次改动。
    """
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE doc_library SET is_public = FALSE "
            "WHERE is_public = TRUE AND (review_status IS NULL OR review_status <> 'APPROVED')"
        ))


def init_db():
    """完成有序迁移和结构校验后，才允许应用初始化账号和历史任务。"""
    _ensure_database_exists()
    migrate(engine)
    _preserve_library_privacy(engine)
    _init_top_account()
    _migrate_legacy_tasks()


def get_db() -> Session:
    """获取数据库会话（用于 FastAPI 依赖注入）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
