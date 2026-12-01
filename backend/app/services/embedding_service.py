"""文本向量化（embedding）服务

定位：把文字编码成定长浮点数组，供 Meilisearch 的语义检索通道使用。
它本身不做检索、不生成文字、不做摘要——只负责产出"可以比距离的数字"。

两类调用方：
    · 索引侧（document_search_service 建索引时）：把 chunk 正文编码后写入 `_vectors`
    · 查询侧（搜索时）：把用户那一句话编码成同一坐标系的向量

降级契约（很重要）：
    `embed_texts()` 失败时返回 None，不抛异常。调用方据此退回纯关键词检索。
    "语义能力缺失"是可降级状态，不应该表现为搜索故障（5xx）。

为什么需要 MySQL 缓存（详见 models/embedding_cache.py 的注释）：
    索引同步采用"整篇删掉再重建"，不留账本的话，改个标题就会把整篇正文
    重新送去付费编码。缓存键包含模型名与维度，换模型不会误用旧向量。
"""

import hashlib
import logging
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional, Protocol

import httpx

from app.config import settings
from app.models.embedding_cache import DocChunkEmbedding

logger = logging.getLogger(__name__)

# 语义能力不可用时的统一提示（调用方用于前端/日志）
EMBEDDING_UNAVAILABLE = "向量化服务不可用，已降级为关键词检索"


class EmbeddingProvider(Protocol):
    """向量化提供方契约"""

    dimensions: int

    def embed(self, texts: List[str]) -> List[List[float]]:
        """把若干条独立文本各自编码成向量，顺序与入参一致。"""
        ...


class ArkEmbeddingProvider:
    """火山方舟向量化

    两种端点，能力不同：
        text       POST /embeddings             input 是字符串数组，一次可编码多条
        multimodal POST /embeddings/multimodal  input 是"一条多模态输入"的组成部分，
                                                一次请求只出一个向量（无法批量）

    因为 multimodal 无法批量，单条 ~220ms，8000 个分块串行要半小时，
    所以这里用线程池并发（默认 8 路 → 约 4 分钟），并对 429/5xx 做指数退避。
    """

    def __init__(self, cfg) -> None:
        self.api_base = cfg.api_base.rstrip("/")
        self.api_key = cfg.api_key
        self.model = cfg.model
        self.endpoint = cfg.endpoint
        self.dimensions = cfg.dimensions
        self.batch_size = max(1, cfg.batch_size)
        self.concurrency = max(1, cfg.concurrency)
        self.timeout = cfg.timeout_seconds

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.timeout,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            proxy=None,
        )

    def _post(self, client: httpx.Client, path: str, payload: dict) -> dict:
        """带重试的单次请求：429 与 5xx 退避重试，其余错误立即抛出。"""
        attempts = 3
        delay = 1.0
        last_exc = None
        for attempt in range(attempts):
            try:
                response = client.post(f"{self.api_base}{path}", json=payload)
                if response.status_code in (429, 500, 502, 503, 504):
                    if attempt == attempts - 1:
                        response.raise_for_status()
                    retry_after = response.headers.get("Retry-After")
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else delay
                    logger.warning(
                        "Embedding 请求 %s（第 %s/%s 次），%.1fs 后重试",
                        response.status_code, attempt + 1, attempts, wait,
                    )
                    time.sleep(min(wait, 15.0))
                    delay *= 2
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.TransportError as exc:  # 连接/超时
                last_exc = exc
                if attempt == attempts - 1:
                    raise
                logger.warning(
                    "Embedding 网络异常（第 %s/%s 次）: %s，%.1fs 后重试",
                    attempt + 1, attempts, type(exc).__name__, delay,
                )
                time.sleep(delay)
                delay *= 2
        raise RuntimeError(f"Embedding 重试耗尽: {last_exc}")

    def _embed_one(self, client: httpx.Client, text: str) -> List[float]:
        data = self._post(
            client,
            "/embeddings/multimodal",
            {"model": self.model, "input": [{"type": "text", "text": text}]},
        )
        return list(data["data"]["embedding"])

    def _embed_multimodal(self, client: httpx.Client, texts: List[str]) -> List[List[float]]:
        if len(texts) == 1 or self.concurrency == 1:
            return [self._embed_one(client, text) for text in texts]

        vectors: List[Optional[List[float]]] = [None] * len(texts)
        failures: List[Exception] = []

        def worker(index: int, text: str) -> None:
            try:
                vectors[index] = self._embed_one(client, text)
            except Exception as exc:  # noqa: BLE001 - 收集后统一抛出
                failures.append(exc)

        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = [
                pool.submit(worker, index, text) for index, text in enumerate(texts)
            ]
            for future in as_completed(futures):
                future.result()  # 传播 worker 内的意外异常

        if failures:
            raise failures[0]
        if any(vector is None for vector in vectors):
            raise RuntimeError("Embedding 并发结果不完整")
        return vectors  # type: ignore[return-value]

    def _embed_batch(self, client: httpx.Client, texts: List[str]) -> List[List[float]]:
        vectors: List[List[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start:start + self.batch_size]
            data = self._post(client, "/embeddings", {"model": self.model, "input": batch})
            items = sorted(data["data"], key=lambda item: item.get("index", 0))
            vectors.extend(list(item["embedding"]) for item in items)
        return vectors

    def embed(self, texts: List[str]) -> List[List[float]]:
        with self._client() as client:
            if self.endpoint == "multimodal":
                return self._embed_multimodal(client, texts)
            return self._embed_batch(client, texts)


class LocalEmbeddingProvider:
    """本地向量化（fastembed + onnxruntime，不含 torch，可完全离线）

    需额外安装：pip install fastembed
    模型名见 https://qdrant.github.io/fastembed/examples/Supported_Models/
    """

    _model_cache = {}
    _lock = threading.Lock()

    def __init__(self, cfg) -> None:
        self.model_name = cfg.local_model or cfg.model
        self.dimensions = cfg.dimensions
        self._model = self._load_model(self.model_name)

    @classmethod
    def _load_model(cls, name: str):
        if name in cls._model_cache:
            return cls._model_cache[name]
        with cls._lock:
            if name in cls._model_cache:
                return cls._model_cache[name]
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:  # pragma: no cover - 依赖缺失路径
                raise RuntimeError(
                    "local provider 需要安装 fastembed：pip install fastembed"
                ) from exc
            model = TextEmbedding(model_name=name)
            cls._model_cache[name] = model
            logger.info("本地 embedding 模型已加载: %s", name)
            return model

    def embed(self, texts: List[str]) -> List[List[float]]:
        return [list(vector) for vector in self._model.embed(texts)]


# ---------------------------------------------------------------- 序列化


def _normalize(text: str) -> str:
    return (text or "").strip()


def content_hash(model: str, dimensions: int, text: str) -> str:
    """内容指纹：模型名与维度参与哈希，换模型不会误用旧向量。"""
    payload = f"{model}|{dimensions}|{_normalize(text)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _pack(vector: List[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def _unpack(blob: bytes, dimensions: int) -> Optional[List[float]]:
    if not blob or len(blob) != dimensions * 4:
        return None
    return list(struct.unpack(f"<{dimensions}f", blob))


# ---------------------------------------------------------------- 缓存


def _cache_load(hashes: List[str], dimensions: int) -> dict:
    """按 hash 批量取向量；任何 DB 异常都只降级，不影响主流程。"""
    if not hashes:
        return {}
    try:
        from app.database import SessionLocal

        with SessionLocal() as db:
            rows = (
                db.query(DocChunkEmbedding)
                .filter(DocChunkEmbedding.hash.in_(hashes))
                .all()
            )
            result = {}
            for row in rows:
                vector = _unpack(row.vector, dimensions)
                if vector is not None:
                    result[row.hash] = vector
            return result
    except Exception as exc:  # noqa: BLE001 - 缓存不可用不影响功能
        logger.warning("Embedding 缓存读取失败（按未命中处理）: %s", exc)
        return {}


def _cache_store(entries: List[tuple]) -> None:
    """写入新算出的向量；entries = [(hash, model, dimensions, vector)]"""
    if not entries:
        return
    # 同一批里可能出现相同的 hash（重复文档、重叠切片），直接 INSERT 会撞主键
    unique = {}
    for entry in entries:
        unique.setdefault(entry[0], entry)
    entries = list(unique.values())
    try:
        from app.database import SessionLocal

        with SessionLocal() as db:
            existing = {
                row[0]
                for row in db.query(DocChunkEmbedding.hash)
                .filter(DocChunkEmbedding.hash.in_([e[0] for e in entries]))
                .all()
            }
            for key, model, dimensions, vector in entries:
                if key in existing:
                    continue
                db.add(
                    DocChunkEmbedding(
                        hash=key,
                        model=model,
                        dimensions=dimensions,
                        vector=_pack(vector),
                    )
                )
            db.commit()
    except Exception as exc:  # noqa: BLE001 - 写缓存失败只影响下次成本
        logger.warning("Embedding 缓存写入失败（不影响本次结果）: %s", exc)


# ---------------------------------------------------------------- 对外入口


_provider_lock = threading.Lock()
_provider = None
_provider_key = None


def is_enabled() -> bool:
    cfg = settings.embedding
    return bool(cfg.enabled and (cfg.provider == "local" or cfg.api_key))


def effective_model() -> str:
    """当前实际使用的模型标识（参与缓存键，不能是空串或未解析的占位符）。"""
    cfg = settings.embedding
    return (cfg.local_model if cfg.provider == "local" else cfg.model) or ""


_warned_chunk_mismatch = set()


def _warn_if_chunk_too_long() -> None:
    """chunk 比 embedding 窗口还长时，尾部内容会被静默丢掉。

    这是最容易发生又最难察觉的一类退化：不影响任何报错，只是语义检索变差。
    同一组参数只告警一次，避免 provider 重建时刷屏。
    """
    chunk_size = settings.search.chunk_size_chars
    window = settings.embedding.max_chars_per_chunk
    if chunk_size <= window:
        return
    key = (chunk_size, window)
    if key in _warned_chunk_mismatch:
        return
    _warned_chunk_mismatch.add(key)
    logger.warning(
        "配置不一致：search.chunk_size_chars=%s 大于 embedding.max_chars_per_chunk=%s，"
        "每个分块只有前 %s 字会被向量化，其余内容不会进入语义检索。"
        "建议把 chunk_size_chars 下调到 %s 附近。",
        chunk_size, window, window, window,
    )



def _get_provider() -> Optional[EmbeddingProvider]:
    """按配置构建 provider；配置项变化时自动重建。"""
    global _provider, _provider_key
    if not is_enabled():
        return None

    cfg = settings.embedding
    key = (cfg.provider, cfg.endpoint, cfg.model, cfg.local_model, cfg.api_key,
           cfg.dimensions, cfg.batch_size, cfg.concurrency)
    with _provider_lock:
        if _provider is not None and _provider_key == key:
            return _provider
        try:
            if cfg.provider == "local":
                _provider = LocalEmbeddingProvider(cfg)
            else:
                _provider = ArkEmbeddingProvider(cfg)
            _provider_key = key
            _warn_if_chunk_too_long()
            logger.info(
                "Embedding provider 就绪: provider=%s endpoint=%s model=%s dim=%s",
                cfg.provider, cfg.endpoint, effective_model(), cfg.dimensions,
            )
            return _provider
        except Exception as exc:  # noqa: BLE001
            logger.error("Embedding provider 初始化失败，将退回关键词检索: %s", exc)
            _provider = None
            _provider_key = None
            return None


def embed_texts(texts: List[str]) -> Optional[List[Optional[List[float]]]]:
    """把若干条文本编码成向量。

    返回与入参等长的列表，空文本对应 None（调用方跳过该块）；
    整体失败（未启用 / 网络错误 / 鉴权失败）返回 None，调用方据此降级。
    """
    if not texts:
        return []

    provider = _get_provider()
    if provider is None:
        return None

    cfg = settings.embedding
    model_id = effective_model()
    dimensions = cfg.dimensions

    if not model_id:
        logger.error("Embedding 已启用但没有配置模型标识，退回关键词检索")
        return None

    normalized = [_normalize(t) for t in texts]
    # 超长文本截断：模型有效窗口有限，且 chunk 应按 max_chars_per_chunk 设计
    window = cfg.max_chars_per_chunk
    oversized = sum(1 for t in normalized if len(t) > window)
    if oversized:
        logger.warning(
            "有 %s 条文本超过 embedding 窗口 %s 字，将被截断后再向量化（尾部内容不参与语义检索）",
            oversized, window,
        )
    truncated = [t[:window] for t in normalized]
    hashes = [content_hash(model_id, dimensions, t) if t else "" for t in truncated]

    cached = {}
    if cfg.cache_enabled:
        cached = _cache_load([h for h in hashes if h], dimensions)

    results: List[Optional[List[float]]] = [None] * len(texts)
    # 去重：重叠切片和重复导入会让同一段文字在一批里出现多次。
    # 不去重就等于同一段文字重复付费编码，写缓存时还会撞主键。
    pending: dict = {}
    for index, text in enumerate(truncated):
        if not text:
            continue
        hit = cached.get(hashes[index])
        if hit is not None:
            results[index] = hit
        else:
            pending.setdefault(text, []).append(index)

    hit_count = sum(
        1 for index, text in enumerate(truncated) if text and results[index] is not None
    )
    if pending:
        unique_texts = list(pending.keys())
        try:
            fresh = provider.embed(unique_texts)
        except Exception as exc:  # noqa: BLE001 - 降级而非失败
            logger.warning(
                "Embedding 调用失败，本次退回关键词检索: %s: %s",
                type(exc).__name__, str(exc)[:300],
            )
            return None

        if len(fresh) != len(unique_texts):
            logger.warning(
                "Embedding 返回条数不符: 期望 %s 实际 %s", len(unique_texts), len(fresh)
            )
            return None

        new_entries = []
        for text, vector in zip(unique_texts, fresh):
            if len(vector) != dimensions:
                logger.warning(
                    "Embedding 维度不符（配置 %s，实际 %s），请用 "
                    "app/scripts/check_embedding.py 复测后修正配置",
                    dimensions, len(vector),
                )
                return None
            for index in pending[text]:
                results[index] = vector
            new_entries.append(
                (content_hash(model_id, dimensions, text), model_id, dimensions, vector)
            )
        if cfg.cache_enabled:
            _cache_store(new_entries)

    logger.info(
        "Embedding 完成: 分块 %s 个，去重后待算 %s 段，缓存命中 %s 个，model=%s dim=%s",
        len(texts), len(pending), hit_count, model_id, dimensions,
    )
    return results


def embed_query(text: str) -> Optional[List[float]]:
    """编码一条查询文本；失败返回 None（调用方降级为纯关键词）。"""
    vectors = embed_texts([text])
    if not vectors:
        return None
    return vectors[0]


def describe() -> dict:
    """供 /api/health 或调试输出当前向量化状态。"""
    cfg = settings.embedding
    return {
        "enabled": is_enabled(),
        "provider": cfg.provider,
        "endpoint": cfg.endpoint if cfg.provider == "ark" else None,
        "model": effective_model(),
        "dimensions": cfg.dimensions,
        "cache_enabled": cfg.cache_enabled,
        "hybrid_enabled": settings.search.hybrid_enabled,
        "semantic_ratio": settings.search.semantic_ratio,
    }
