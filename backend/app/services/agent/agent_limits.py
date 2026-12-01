"""站内助手的预算与频控（进程内实现）。

与 `captcha_service` 的取舍一致：单进程 uvicorn 假设，进程内 dict 即可。
将来若上多 worker，把 `_USAGE` / `_CONVERSATIONS` 换成 Redis 即可，接口不变。

设计文档 3.6 的三档参数：游客 / 正式用户 / admin+top。
"""

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from app.config import settings
from app.models.user import SysUser, UserType

logger = logging.getLogger(__name__)

GUEST = "guest"
USER = "user"
STAFF = "staff"


class AgentQuotaExceeded(RuntimeError):
    """今日对话条数或每分钟请求数超限。"""

    def __init__(self, message: str, code: str = "quota_exceeded") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def tier_of(user: SysUser) -> str:
    if user.user_type in (UserType.ADMIN, UserType.TOP):
        return STAFF
    if user.user_type == UserType.GUEST:
        return GUEST
    return USER


@dataclass
class TierLimits:
    daily_messages: int
    per_minute: int
    max_input_chars: int
    max_tool_rounds: int
    max_tool_result_chars: int
    history_turns: int
    daily_tokens: int


def limits_for(user: SysUser) -> TierLimits:
    cfg = settings.agent.limits
    tier = tier_of(user)
    if tier == STAFF:
        return TierLimits(
            cfg.staff_daily_messages, cfg.staff_per_minute, cfg.staff_max_input_chars,
            cfg.staff_max_tool_rounds, cfg.staff_max_tool_result_chars,
            cfg.staff_history_turns, cfg.staff_daily_tokens,
        )
    if tier == GUEST:
        return TierLimits(
            cfg.guest_daily_messages, cfg.guest_per_minute, cfg.guest_max_input_chars,
            cfg.guest_max_tool_rounds, cfg.guest_max_tool_result_chars,
            cfg.guest_history_turns, cfg.guest_daily_tokens,
        )
    return TierLimits(
        cfg.user_daily_messages, cfg.user_per_minute, cfg.user_max_input_chars,
        cfg.user_max_tool_rounds, cfg.user_max_tool_result_chars,
        cfg.user_history_turns, cfg.user_daily_tokens,
    )


@dataclass
class _Usage:
    day: date
    messages: int = 0
    tokens: int = 0
    recent: deque = field(default_factory=deque)


_USAGE: dict[int, _Usage] = {}


def _usage_of(user_no: int) -> _Usage:
    today = date.today()
    usage = _USAGE.get(user_no)
    if usage is None or usage.day != today:
        usage = _Usage(day=today)
        _USAGE[user_no] = usage
    return usage


def check_and_consume(user: SysUser) -> TierLimits:
    """配额检查 + 记一次对话。超限抛 AgentQuotaExceeded。"""
    limits = limits_for(user)
    usage = _usage_of(user.user_no)
    now = time.monotonic()

    # 每分钟窗口
    while usage.recent and now - usage.recent[0] > 60:
        usage.recent.popleft()
    if limits.per_minute and len(usage.recent) >= limits.per_minute:
        raise AgentQuotaExceeded(
            f"问得有点快，每分钟最多 {limits.per_minute} 次，稍等一下再问。", code="rate_limited"
        )

    if limits.daily_messages and usage.messages >= limits.daily_messages:
        raise AgentQuotaExceeded(
            f"今天的助手额度用完了（{limits.daily_messages} 条），明天再来吧。", code="quota_exceeded"
        )

    usage.messages += 1
    usage.recent.append(now)
    return limits


def record_tokens(user_no: int, tokens: int) -> None:
    if tokens and tokens > 0:
        _usage_of(user_no).tokens += int(tokens)


def usage_snapshot(user: SysUser) -> dict:
    limits = limits_for(user)
    usage = _usage_of(user.user_no)
    return {
        "tier": tier_of(user),
        "messages_today": usage.messages,
        "daily_messages": limits.daily_messages,
        "tokens_today": usage.tokens,
        "daily_tokens": limits.daily_tokens,
    }


def tokens_exceeded(user_no: int, limits: TierLimits) -> bool:
    """token 软上限：超了只降级，不硬失败。"""
    return limits.daily_tokens > 0 and _usage_of(user_no).tokens >= limits.daily_tokens


# ---------------------------------------------------------------- 会话

_CONVERSATIONS: dict[str, dict] = {}
_MAX_CONVERSATIONS = 500


def save_history(conversation_id: str, history: list) -> None:
    ttl = settings.agent.limits.conversation_ttl_seconds
    if len(_CONVERSATIONS) > _MAX_CONVERSATIONS:
        _evict_expired()
        if len(_CONVERSATIONS) > _MAX_CONVERSATIONS:
            # 仍然太多就丢最早的一半
            for key in list(_CONVERSATIONS)[: len(_CONVERSATIONS) // 2]:
                _CONVERSATIONS.pop(key, None)
    _CONVERSATIONS[conversation_id] = {
        "history": history,
        "updated": time.monotonic(),
        "ttl": ttl,
    }


def load_history(conversation_id: Optional[str]) -> list:
    if not conversation_id:
        return []
    entry = _CONVERSATIONS.get(conversation_id)
    if not entry:
        return []
    if time.monotonic() - entry["updated"] > entry["ttl"]:
        _CONVERSATIONS.pop(conversation_id, None)
        return []
    return entry["history"]


def drop_conversation(conversation_id: str) -> bool:
    return _CONVERSATIONS.pop(conversation_id, None) is not None


def _evict_expired() -> None:
    now = time.monotonic()
    for key, entry in list(_CONVERSATIONS.items()):
        if now - entry["updated"] > entry["ttl"]:
            _CONVERSATIONS.pop(key, None)
