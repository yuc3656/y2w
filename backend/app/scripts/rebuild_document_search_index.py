"""全量重建文档全文搜索索引。"""

from app.database import SessionLocal
from app.services.document_search_service import rebuild_document_search_index


def main():
    db = SessionLocal()
    try:
        result = rebuild_document_search_index(db)
        print(
            "Document search index rebuilt: "
            f"items={result['indexed_items']}, "
            f"standalone_tasks={result['indexed_tasks']}, "
            f"chunks={result['indexed_chunks']}, "
            f"index={result['index_name']}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
