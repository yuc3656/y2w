"""助手起草反馈时的暂存区（进程内）。

**为什么要有这一层**：站内助手**不直接写反馈库**。
"这边解决不了 → 帮你提交反馈"是模型提的建议，真正落库必须由用户在卡片上点确认。
所以模型能做的只有把草稿摆出来，写库由 `POST /api/agent/feedback/confirm` 完成，
而它只接受一次性 token——**模型手里没有写反馈的工具**，
它在提示词层面被怎样诱导都写不进去，这比"提示词要求它先问用户"可靠得多。

与 `agent_limits` 同样的取舍：单进程 uvicorn 假设，进程内 dict 即可；
将来上多 worker 换成 Redis 就行，接口不用动。
"""

import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

DRAFT_TTL_SECONDS = 1800      # 30 分钟没确认就作废
_MAX_DRAFTS = 300


@dataclass
class FeedbackDraft:
    token: str
    user_no: int
    category: str
    title: str
    content: str
    related_task_id: Optional[str] = None
    created_at: float = field(default_factory=time.monotonic)

    def expired(self) -> bool:
        return time.monotonic() - self.created_at > DRAFT_TTL_SECONDS

    def card(self) -> dict:
        """渲染给前端的确认卡片。**不含任何 token 之外的敏感信息**。"""
        return {
            "type": "feedback_draft",
            "token": self.token,
            "category": self.category,
            "title": self.title,
            "content": self.content,
            "related_task_id": self.related_task_id,
            "confirm_label": "确认提交反馈",
            "cancel_label": "我再改改",
            "expires_in_minutes": DRAFT_TTL_SECONDS // 60,
        }


_DRAFTS: dict[str, FeedbackDraft] = {}


def _evict() -> None:
    for token, draft in list(_DRAFTS.items()):
        if draft.expired():
            _DRAFTS.pop(token, None)
    if len(_DRAFTS) > _MAX_DRAFTS:
        for token in list(_DRAFTS)[: len(_DRAFTS) // 2]:
            _DRAFTS.pop(token, None)


def create_draft(
    user_no: int,
    category: str,
    title: str,
    content: str,
    related_task_id: Optional[str] = None,
) -> FeedbackDraft:
    _evict()
    token = secrets.token_urlsafe(12)
    draft = FeedbackDraft(
        token=token,
        user_no=user_no,
        category=category,
        title=title,
        content=content,
        related_task_id=related_task_id,
    )
    _DRAFTS[token] = draft
    logger.info("[agent] 起草反馈草稿 user_no=%s category=%s", user_no, category)
    return draft


def pop_draft(token: str, user_no: int) -> Optional[FeedbackDraft]:
    """取出并销毁草稿。**只认创建者**，别人的 token 一律当作不存在。"""
    draft = _DRAFTS.get(token or "")
    if draft is None:
        return None
    if draft.expired():
        _DRAFTS.pop(token, None)
        return None
    if draft.user_no != user_no:
        # 不删别人的草稿，也不透露它存在
        return None
    _DRAFTS.pop(token, None)
    return draft
