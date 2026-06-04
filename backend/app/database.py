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


def init_db():
    """初始化数据库，自动创建库和表"""
    _ensure_database_exists()
    Base.metadata.create_all(bind=engine)


def get_db() -> Session:
    """获取数据库会话（用于 FastAPI 依赖注入）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
