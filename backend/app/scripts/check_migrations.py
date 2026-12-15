"""只读核对当前配置指向的 MySQL，绝不运行升级。"""
from app.database import engine
from app.migrations import STEPS, applied_versions


def main():
    with engine.connect() as conn:
        conn.exec_driver_sql("START TRANSACTION READ ONLY")
        try:
            applied = applied_versions(conn)
            for step in STEPS:
                step.validate(conn)
                state = "已登记" if step.VERSION in applied else "结构兼容，尚未登记"
                print(step.VERSION, state)
        finally:
            conn.rollback()


if __name__ == "__main__":
    main()
