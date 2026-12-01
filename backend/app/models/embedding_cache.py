"""文档分块向量缓存

作用只有一件事：把"这段文字用这个模型算出来的向量"持久化下来，
避免重复向 embedding API 付费。

为什么需要它（而不是只用 Meilisearch 里的向量）：
    `document_search_service` 同步索引的方式是"整篇删掉再重建"
    （delete_documents → add_documents）。如果没有这份账本，
    改标题、改公开状态、把文档加进第二个库——正文一个字没变——
    都会把整篇正文重新送去编码一次。

键的设计：hash = sha1(模型名|维度|正文)
    模型名与维度参与哈希，所以换模型不会误用旧向量，也不需要手动失效。

可丢弃性：整张表清空后检索功能完全正常，只是下次重建要重新付费计算。
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.task import Base


class DocChunkEmbedding(Base):
    """一个文本分块对应的向量（内容寻址）"""

    __tablename__ = "doc_chunk_embedding"

    hash: Mapped[str] = mapped_column(
        String(40), primary_key=True, comment="sha1(模型名|维度|规范化正文)"
    )
    model: Mapped[str] = mapped_column(String(64), nullable=False, comment="向量化模型标识")
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False, comment="向量维度")
    # 2048 维 float32 = 8192 字节；4096 维 = 16384 字节，BLOB(64KB) 足够
    vector: Mapped[bytes] = mapped_column(
        LargeBinary, nullable=False, comment="float32 小端紧凑二进制"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="首次计算时间"
    )
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="最后一次命中时间"
    )

    def __repr__(self) -> str:  # pragma: no cover - 仅调试
        return f"<DocChunkEmbedding {self.hash[:8]} model={self.model} dim={self.dimensions}>"
