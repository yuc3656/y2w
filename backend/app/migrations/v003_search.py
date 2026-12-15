"""索引队列与业务数据使用相同的事务引擎。"""
from sqlalchemy import inspect

from app.models import SearchJob

VERSION = "003_search"


def upgrade(conn):
    SearchJob.__table__.create(conn, checkfirst=True)


def validate(bind):
    inspector = inspect(bind)
    name = SearchJob.__tablename__
    columns = {c["name"] for c in inspector.get_columns(name)}
    if (not set(SearchJob.__table__.columns.keys()) <= columns
            or inspector.get_pk_constraint(name)["constrained_columns"] != ["kind", "target"]):
        raise RuntimeError("search_job 结构不兼容，请核对索引队列表")
    if bind.dialect.name == "mysql" and inspector.get_table_options(name).get("mysql_engine", "").lower() != "innodb":
        raise RuntimeError("search_job 需要 InnoDB 才能与业务数据一起提交")
