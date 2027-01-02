"""MySQL 有序前向迁移。DDL 会隐式提交，每一步必须允许从中断处重跑。"""
import logging
from contextlib import contextmanager

from sqlalchemy import inspect, text

from . import v001_legacy, v002_execution, v003_search, v004_oss_upload

logger = logging.getLogger(__name__)
STEPS = (v001_legacy, v002_execution, v003_search, v004_oss_upload)


def applied_versions(conn):
    if not inspect(conn).has_table("y2w_schema_migration"):
        return []
    versions = list(conn.exec_driver_sql("SELECT version FROM y2w_schema_migration ORDER BY version").scalars())
    if versions != [step.VERSION for step in STEPS][:len(versions)]:
        raise RuntimeError("数据库迁移版本未知或不连续，停止自动升级")
    return versions


@contextmanager
def migration_lock(engine, timeout=30):
    # 命名锁属于连接，不因 MySQL 的 DDL 隐式提交而释放。
    with engine.connect() as conn:
        name = conn.exec_driver_sql("SELECT CONCAT('y2w:', SHA1(DATABASE()))").scalar_one()
        if conn.scalar(text("SELECT GET_LOCK(:name, :timeout)"), {"name": name, "timeout": timeout}) != 1:
            raise RuntimeError("无法获取数据库迁移锁")
        try:
            yield conn
        finally:
            try:
                conn.rollback()
                conn.scalar(text("SELECT RELEASE_LOCK(:name)"), {"name": name})
            except Exception:
                conn.invalidate()
                raise


def migrate(engine, *, timeout=30):
    if engine.dialect.name != "mysql":
        raise ValueError("仅支持 MySQL 数据库迁移")
    with migration_lock(engine, timeout) as conn:
        conn.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS y2w_schema_migration ("
            "version VARCHAR(64) PRIMARY KEY, applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP"
            ") ENGINE=InnoDB"
        )
        applied = applied_versions(conn)
        for step in STEPS:
            if step.VERSION not in applied:
                logger.info("执行数据库迁移 %s", step.VERSION)
                step.upgrade(conn)
            step.validate(conn)
            if step.VERSION not in applied:
                conn.execute(text("INSERT INTO y2w_schema_migration (version) VALUES (:v)"), {"v": step.VERSION})
                conn.commit()
                logger.info("数据库迁移通过 %s", step.VERSION)
