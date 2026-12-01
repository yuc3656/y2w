"""全量重建文档全文搜索索引。

用法：
    # 常规重建（沿用现有索引设置）
    python -m app.scripts.rebuild_document_search_index

    # 只看将要处理多少分块 / 预计多少向量化调用，不写索引
    python -m app.scripts.rebuild_document_search_index --stats

    # 换 embedding 模型（维度变化）后必须重建索引
    python -m app.scripts.rebuild_document_search_index --recreate-index

    # 强制给所有分块重算向量（跳过 MySQL 缓存）——平时不需要
    python -m app.scripts.rebuild_document_search_index --no-cache

什么时候需要 --recreate-index：
    Meilisearch 的 embedder 维度不能原地修改。换 embedding 模型（2048 → 其他维度）
    后必须先删索引再建，否则写入向量会失败。只改 chunk 大小、或从"无向量"升级到
    "有向量"时，普通重建即可。
"""

import argparse
import logging

from app.config import settings
from app.database import SessionLocal
from app.models.document import DocItem
from app.models.task import TaskStatus, TranscribeTask
from app.services import embedding_service
from app.services.document_search_service import (
    _build_documents,
    _build_task_documents,
    _load_item_context,
    get_search_client,
    rebuild_document_search_index,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx 的 INFO 日志会把每一次 embedding 请求都打出来，淹没真正有用的信息
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("rebuild_search")


def _load_source_texts(db):
    """读取所有会进入索引的原始正文（未分块），用于按不同 chunk 尺寸试算规模。"""
    from app.services.document_search_service import _load_body_sources

    sources = []
    item_ids = [row[0] for row in db.query(DocItem.id).order_by(DocItem.id.asc()).all()]
    for item_id in item_ids:
        context = _load_item_context(db, item_id)
        if not context:
            continue
        _item, _library, task = context
        sources.extend(text for _src, text in _load_body_sources(task))

    archived_task_exists = db.query(DocItem.id).filter(
        DocItem.task_id == TranscribeTask.task_id
    ).exists()
    task_ids = [
        row[0]
        for row in db.query(TranscribeTask.task_id)
        .filter(
            TranscribeTask.status == TaskStatus.COMPLETED,
            ~archived_task_exists,
        )
        .order_by(TranscribeTask.id.asc())
        .all()
    ]
    for task_id in task_ids:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if task:
            sources.extend(text for _src, text in _load_body_sources(task))
    return sources


def _count_chunks(text: str, size: int, overlap: int) -> int:
    return -(-len(text) // max(1, size - overlap))


# 实测：800 汉字 ≈ 259 token（doubao-embedding-vision-251215）
TOKENS_PER_CHAR = 259 / 800


def _print_stats(db):
    sources = _load_source_texts(db)
    total_chars = sum(len(t) for t in sources)
    window = settings.embedding.max_chars_per_chunk
    dims = settings.embedding.dimensions
    vector_bytes = dims * 4

    print("=" * 70)
    print("索引规模统计（不写任何数据）")
    print(f"  正文来源数          : {len(sources)}（每篇 optimized.txt / transcript.txt）")
    print(f"  正文字符总数        : {total_chars:,}")
    print(f"  索引名              : {settings.search.index_name}")
    print(f"  embedding           : enabled={embedding_service.is_enabled()} "
          f"model={embedding_service.effective_model() or '(未配置)'} dim={dims}")
    print()
    print("  不同 chunk 尺寸的代价对比（overlap 取 size 的 15%）")
    print("  注意：token 成本与 chunk 尺寸基本无关（由正文总量与重叠率决定）；")
    print("        真正随 chunk 尺寸变化的是【向量占用的内存】。")
    print(f"  {'chunk/重叠':<12}{'分块数':>9}{'向量存储':>11}{'首次token':>12}  备注")
    for size in (600, 800, 1000, 1200, 1500, 2000, 3000):
        overlap = int(size * 0.15)
        chunks = sum(_count_chunks(t, size, overlap) for t in sources)
        tokens = int(chunks * min(size, window) * TOKENS_PER_CHAR)
        mb = chunks * vector_bytes / 1024 / 1024
        note = "" if size <= window else f"需把向量窗口调大到 >= {size}"
        print(f"  {size}/{overlap:<10}{chunks:>9,}{mb:>9.0f}MB{tokens:>12,}  {note}")
    print()
    print(f"  当前配置 chunk={settings.search.chunk_size_chars} "
          f"overlap={settings.search.chunk_overlap_chars} "
          f"向量窗口={window}")
    if settings.search.chunk_size_chars > window:
        print(f"  ⚠ chunk 大于向量窗口：每个分块只有前 {window} 字会被向量化，"
              f"覆盖率仅 {window/settings.search.chunk_size_chars:.0%}")
    print("=" * 70)


def _ensure_cache_table() -> None:
    """重建脚本不跑 init_db，这里单独创建向量缓存表（幂等）。

    没有这张表时缓存会静默失效——所有分块都会重新付费调用 embedding，
    所以重建前必须先确保它存在。
    """
    try:
        from app.database import engine
        from app.models.embedding_cache import DocChunkEmbedding

        DocChunkEmbedding.__table__.create(bind=engine, checkfirst=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("确保向量缓存表存在时出错（本次将不使用缓存）: %s", exc)


def main():
    parser = argparse.ArgumentParser(description="重建文档全文搜索索引")
    parser.add_argument("--stats", action="store_true", help="只统计，不写索引")
    parser.add_argument("--recreate-index", action="store_true",
                        help="先删除索引再重建（换 embedding 模型后必须用）")
    parser.add_argument("--no-cache", action="store_true",
                        help="跳过 MySQL 向量缓存，强制重新调用 embedding")
    parser.add_argument("--resume", action="store_true",
                        help="断点续跑：不删现有文档，只补写索引里缺失的分块")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.stats:
            _print_stats(db)
            return 0

        if args.no_cache:
            settings.embedding.cache_enabled = False
            logger.info("已关闭向量缓存：所有分块将重新调用 embedding")
        elif settings.embedding.cache_enabled and embedding_service.is_enabled():
            _ensure_cache_table()

        if args.recreate_index:
            client = get_search_client(required=True)
            try:
                client.delete_index(settings.search.index_name)
                logger.info("已删除索引 %s", settings.search.index_name)
            except Exception as exc:  # noqa: BLE001 - 不存在时忽略
                logger.warning("删除索引失败（可能本就不存在）: %s", exc)
            # 索引被删后配置需重新下发
            import app.services.document_search_service as dss

            dss._index_ready = False

        result = rebuild_document_search_index(db, resume=args.resume)
        print(
            "Document search index rebuilt: "
            f"items={result['indexed_items']}, "
            f"standalone_tasks={result['indexed_tasks']}, "
            f"expected_chunks={result['indexed_chunks']}, "
            f"written_chunks={result.get('written_chunks')}, "
            f"index={result['index_name']}"
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
