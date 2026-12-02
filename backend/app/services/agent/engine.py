"""Agent 引擎：把 pydantic-ai 包成统一的 AgentEvent 流。

分工（设计文档 0.1）：
- **框架管**：消息序列化、工具 schema 生成、参数校验、流式 token、provider 切换
- **自研 harness 管**：工具注册表 + 权限门、事件协议、预算与频控、降级、审计日志

换引擎只改本文件：对外只暴露 `stream_agent()`，产出 `{"event": ..., "data": ...}`。
"""

import asyncio
import logging
import os
import uuid
from typing import AsyncIterator, Optional

# 必须在 import pydantic_ai 之前设置，否则会打印启动横幅
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.user import SysUser
from app.services.agent import agent_limits
from app.services.agent.agent_prompts import build_system_prompt
from app.services.agent.agent_tools import (
    DIAGNOSE_TOOL,
    DRAFT_FEEDBACK_TOOL,
    EXPORT_TOOL,
    MANAGE_NOTE_TOOL,
    QUERY_FEEDBACK_TOOL,
    QUERY_LIBRARY_TOOL,
    QUERY_TASKS_TOOL,
    QUOTA_TOOL,
    REQUEST_UPLOAD_TOOL,
    RETRY_TASK_TOOL,
    SEARCH_TOOL,
    SUBMIT_URL_TOOL,
    UPDATE_SETTINGS_TOOL,
)
from app.services.agent.tool_registry import (
    ToolArgumentError,
    ToolContext,
    ToolDenied,
    ToolResult,
    ToolSpec,
    available_tools,
)

logger = logging.getLogger(__name__)


def _model_for(user: SysUser):
    """按配置构建 OpenAI 兼容模型（复用 llm.providers 里的同名 provider）。"""
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    agent_cfg = settings.agent
    provider_cfg = settings.llm.get_provider_config(agent_cfg.provider)
    # 独立凭证优先：填了 agent.api_key/api_base 就用它，否则回落到 provider 配置
    base_url = agent_cfg.api_base or provider_cfg.api_base
    api_key = agent_cfg.api_key or provider_cfg.api_key
    model_name = agent_cfg.model or provider_cfg.model
    if not api_key:
        raise RuntimeError(f"agent provider '{agent_cfg.provider}' 缺少 api_key")
    if agent_cfg.api_key:
        logger.info("[agent] 使用独立凭证: base=%s model=%s", base_url, model_name)
    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(base_url=base_url, api_key=api_key),
    )


def _model_label() -> str:
    agent_cfg = settings.agent
    try:
        provider_cfg = settings.llm.get_provider_config(agent_cfg.provider)
    except Exception:  # noqa: BLE001
        return agent_cfg.model or agent_cfg.provider
    return f"{agent_cfg.provider}:{agent_cfg.model or provider_cfg.model}"


def _run_tool(spec: ToolSpec, ctx: ToolContext, limits, payload: dict) -> str:
    """统一的工具执行外壳：校验 → 权限门 → 执行 → 截断。"""
    try:
        args = spec.schema(**payload)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        return f"参数不合法：{first.get('loc')} {first.get('msg')}"
    try:
        result: ToolResult = spec.run(ctx, args)
    except ToolDenied as exc:
        logger.info("[agent] 权限门拒绝 %s: %s", spec.name, exc)
        return f"无权执行该操作：{exc}。请向用户解释，不要重试。"
    except ToolArgumentError as exc:
        return f"参数有问题：{exc}。请修正后重试，或直接告诉用户正确做法。"
    except Exception as exc:  # noqa: BLE001 - 兜底：不把堆栈给模型
        logger.error("[agent] 工具 %s 异常: %s", spec.name, exc, exc_info=True)
        return "工具执行出错。请如实告诉用户这次操作失败了，不要编造结果。"

    summary = result.summary or ""
    limit = limits.max_tool_result_chars
    if len(summary) > limit:
        summary = summary[:limit] + "\n…（结果过长已截断）"
    logger.info("[agent] 工具 %s 完成，ok=%s 长度=%s", spec.name, result.ok, len(summary))
    return summary


def _usage_of(event) -> tuple[int, int]:
    """从运行结果里尽量取到 token 用量（不同版本字段名不同，全部兜底）。

    注意 `result.usage` 是 property 而不是方法，调用它会触发 pydantic-ai 的
    弃用警告，所以这里只取值、不调用。
    """
    try:
        usage = getattr(event.result, "usage", None)
        if usage is None:
            return 0, 0
        total = int(getattr(usage, "total_tokens", 0) or 0)
        requests = int(getattr(usage, "requests", 0) or 0)
        return total, requests
    except Exception:  # noqa: BLE001
        return 0, 0


# ---------------------------------------------------------------- 工具注册
#
# 每个工具都用**独立的工厂函数**注册。不能在一个函数里连续 `spec = tool_specs[...]`
# 再定义工具：内层函数捕获的是变量而不是值，五个工具会全部指向最后绑定的那个
# spec（实测表现为"搜文档"实际执行了"给上传卡片"）。

def _register_search(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def search_documents(query: str, scope: str = "all", limit: int = 5) -> str:
        return _run_tool(spec, ctx, limits, {"query": query, "scope": scope, "limit": limit})


def _register_submit_url(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def submit_url_task(url: str, asr_model: str | None = None) -> str:
        # 不传就交给工具按"用户个人设置里的默认引擎"解析
        return _run_tool(spec, ctx, limits, {"url": url, "asr_model": asr_model})


def _register_query_tasks(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def query_tasks(
        op: str = "list",
        task_id: str | None = None,
        kind: str = "transcript",
        offset: int = 0,
        max_chars: int = 3000,
        status: str | None = None,
        keyword: str | None = None,
        days: int | None = None,
        limit: int = 5,
    ) -> str:
        return _run_tool(spec, ctx, limits, {
            "op": op, "task_id": task_id, "kind": kind, "offset": offset, "max_chars": max_chars,
            "status": status, "keyword": keyword, "days": days, "limit": limit,
        })


def _register_update_settings(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def update_my_settings(
        theme: str | None = None,
        reading_font: int | None = None,
        reading_align: str | None = None,
        reading_width: str | None = None,
        default_asr_model: str | None = None,
        display_name: str | None = None,
    ) -> str:
        return _run_tool(spec, ctx, limits, {
            "theme": theme,
            "reading_font": reading_font,
            "reading_align": reading_align,
            "reading_width": reading_width,
            "default_asr_model": default_asr_model,
            "display_name": display_name,
        })


def _register_query_library(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def query_my_library(
        scope: str = "mine",
        lib_id: int | None = None,
        keyword: str | None = None,
        limit: int = 5,
    ) -> str:
        return _run_tool(spec, ctx, limits, {
            "scope": scope, "lib_id": lib_id, "keyword": keyword, "limit": limit,
        })


def _register_query_feedback(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def query_my_feedback(
        feedback_no: str | None = None,
        after_id: int = 0,
        category: str | None = None,
        keyword: str | None = None,
        unread_only: bool = False,
        limit: int = 5,
    ) -> str:
        return _run_tool(spec, ctx, limits, {
            "feedback_no": feedback_no, "after_id": after_id, "category": category,
            "keyword": keyword, "unread_only": unread_only, "limit": limit,
        })


def _register_manage_note(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def manage_note(action: str, task_id: str, content: str | None = None) -> str:
        return _run_tool(spec, ctx, limits, {
            "action": action, "task_id": task_id, "content": content,
        })


def _register_diagnose(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def diagnose_task(task_id: str) -> str:
        return _run_tool(spec, ctx, limits, {"task_id": task_id})


def _register_request_upload(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def request_file_upload(hint: str = "") -> str:
        return _run_tool(spec, ctx, limits, {"hint": hint})


def _register_draft_feedback(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def draft_feedback(
        category: str, title: str, content: str, related_task_id: str | None = None
    ) -> str:
        return _run_tool(spec, ctx, limits, {
            "category": category,
            "title": title,
            "content": content,
            "related_task_id": related_task_id,
        })


def _register_retry_task(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def retry_task(task_id: str) -> str:
        return _run_tool(spec, ctx, limits, {"task_id": task_id})


def _register_quota(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def get_my_quota() -> str:
        return _run_tool(spec, ctx, limits, {})


def _register_export(agent, spec, ctx: ToolContext, limits) -> None:
    @agent.tool_plain(name=spec.name, description=spec.description, sequential=True)
    def export_result(task_id: str, formats: list[str] | None = None) -> str:
        return _run_tool(spec, ctx, limits, {"task_id": task_id, "formats": formats})


_REGISTRARS = {
    "search_documents": _register_search,
    "submit_url_task": _register_submit_url,
    "query_tasks": _register_query_tasks,
    "diagnose_task": _register_diagnose,
    "request_file_upload": _register_request_upload,
    "draft_feedback": _register_draft_feedback,
    "retry_task": _register_retry_task,
    "get_my_quota": _register_quota,
    "export_result": _register_export,
    "update_my_settings": _register_update_settings,
    "query_my_library": _register_query_library,
    "query_my_feedback": _register_query_feedback,
    "manage_note": _register_manage_note,
}


def _build_agent(user: SysUser, ctx: ToolContext, limits):
    """为这次请求构建 Agent；工具按角色裁剪，权限门在工具内部。"""
    from pydantic_ai import Agent

    tool_specs = {spec.name: spec for spec in available_tools(user)}
    system_prompt = build_system_prompt(
        user_label=str(getattr(user, "display_name", None) or getattr(user, "username", "")),
        tier=agent_limits.tier_of(user),
        page=ctx.page,
        task_id=ctx.task_id,
    )
    agent = Agent(
        _model_for(user),
        system_prompt=system_prompt,
        retries=1,
        name="y2w-assistant",
        description="y2w 站内助手",
    )

    for name, registrar in _REGISTRARS.items():
        spec = tool_specs.get(name)
        if spec is not None:
            registrar(agent, spec, ctx, limits)

    return agent, tool_specs


async def stream_agent(
    db: Session,
    user: SysUser,
    message: str,
    conversation_id: Optional[str] = None,
    page: Optional[str] = None,
    task_id: Optional[str] = None,
) -> AsyncIterator[dict]:
    """产出 `{"event": kind, "data": {...}}` 事件流。

    事件类型：meta / text / tool_call / tool_result / card / usage / error / done
    """
    if not settings.agent.enabled:
        yield {"event": "error", "data": {"code": "agent_disabled", "message": "助手功能尚未开启"}}
        return

    try:
        limits = agent_limits.check_and_consume(user)
    except agent_limits.AgentQuotaExceeded as exc:
        yield {"event": "error", "data": {"code": exc.code, "message": exc.message}}
        return

    conversation_id = conversation_id or f"c_{uuid.uuid4().hex[:12]}"
    raw_message = (message or "").strip()
    if not raw_message:
        yield {"event": "error", "data": {"code": "empty_message", "message": "说点什么吧"}}
        return
    truncated = len(raw_message) > limits.max_input_chars
    prompt = raw_message[: limits.max_input_chars]

    from app.database import SessionLocal

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    ctx = ToolContext(
        session_factory=SessionLocal,
        user=user,
        page=page,
        task_id=task_id,
        loop=loop,
    )
    # 请求级会话不再交给工具使用（每个工具自开会话），这里只用于收尾统计
    _ = db
    emitted_cards = 0

    yield {
        "event": "meta",
        "data": {
            "conversation_id": conversation_id,
            "model": _model_label(),
            "tier": agent_limits.tier_of(user),
            "input_truncated": truncated,
        },
    }
    if truncated:
        yield {
            "event": "error",
            "data": {
                "code": "input_truncated",
                "message": f"消息太长，已截断到 {limits.max_input_chars} 字",
            },
        }

    try:
        agent, _specs = _build_agent(user, ctx, limits)
    except Exception as exc:  # noqa: BLE001
        logger.error("[agent] 构建失败: %s", exc, exc_info=True)
        yield {"event": "error", "data": {"code": "agent_unavailable", "message": "助手暂时不可用"}}
        return

    # token 软上限：超了只降级（历史轮数减半、工具轮次收紧）
    history = agent_limits.load_history(conversation_id)
    rounds = limits.max_tool_rounds
    if agent_limits.tokens_exceeded(user.user_no, limits):
        keep = max(0, limits.history_turns // 2)
        history = history[-keep * 2:] if keep else []
        rounds = max(1, min(rounds, 2))
        logger.info("[agent] 用户 %s token 超预算，降级：history=%s rounds=%s",
                    user.user_no, keep, rounds)
    elif history:
        keep = limits.history_turns * 2          # 一问一答两条
        history = history[-keep:]

    try:
        from pydantic_ai.usage import UsageLimits
    except Exception:  # noqa: BLE001
        UsageLimits = None

    usage_limits = None
    if UsageLimits is not None:
        try:
            usage_limits = UsageLimits(request_limit=rounds + 1)
        except TypeError:
            usage_limits = None

    total_tokens = 0
    output_text = ""
    try:
        async with agent.run_stream_events(
            prompt,
            message_history=history or None,
            usage_limits=usage_limits,
        ) as events:
            async for event in events:
                name = type(event).__name__

                if name == "PartStartEvent":
                    part = getattr(event, "part", None)
                    if type(part).__name__ == "TextPart" and getattr(part, "content", ""):
                        output_text += part.content
                        yield {"event": "text", "data": {"delta": part.content}}

                elif name == "PartDeltaEvent":
                    delta = getattr(event, "delta", None)
                    # 只透传正文；思考片段（ThinkingPartDelta）与工具参数增量不透传
                    if type(delta).__name__ == "TextPartDelta":
                        piece = getattr(delta, "content_delta", "") or ""
                        if piece:
                            output_text += piece
                            yield {"event": "text", "data": {"delta": piece}}

                elif name == "FunctionToolCallEvent":
                    part = getattr(event, "part", None)
                    yield {
                        "event": "tool_call",
                        "data": {
                            "call_id": getattr(part, "tool_call_id", ""),
                            "name": getattr(part, "tool_name", ""),
                            "args": (getattr(part, "args", "") or "")[:400],
                        },
                    }

                elif name == "FunctionToolResultEvent":
                    part = getattr(event, "part", None)
                    content = getattr(part, "content", "")
                    yield {
                        "event": "tool_result",
                        "data": {
                            "call_id": getattr(part, "tool_call_id", ""),
                            "name": getattr(part, "tool_name", ""),
                            "ok": not str(content).startswith(("无权", "参数", "工具执行出错")),
                            "summary": str(content)[:300],
                        },
                    }
                    # 工具执行期间收集的卡片在这里下发
                    while emitted_cards < len(ctx.cards):
                        yield {"event": "card", "data": ctx.cards[emitted_cards]}
                        emitted_cards += 1

                elif name == "AgentRunResultEvent":
                    result = getattr(event, "result", None)
                    if result is not None:
                        if not output_text:
                            final = getattr(result, "output", None) or getattr(result, "data", "")
                            output_text = str(final)
                        tokens, requests = _usage_of(event)
                        total_tokens = tokens
                        try:
                            messages = result.all_messages()
                        except Exception:  # noqa: BLE001
                            messages = []
                        if messages:
                            agent_limits.save_history(
                                conversation_id,
                                (history or []) + list(messages),
                            )
                        yield {
                            "event": "usage",
                            "data": {"tokens": tokens, "requests": requests},
                        }

    except Exception as exc:  # noqa: BLE001 - 引擎层兜底
        name = type(exc).__name__
        logger.error("[agent] 运行失败 %s: %s", name, exc, exc_info=True)
        if "UsageLimit" in name:
            message_text = "这个问题需要的步骤有点多，我先停一下。可以换个更具体的问法吗？"
            code = "tool_rounds_exceeded"
        elif "Timeout" in name:
            message_text = "助手有点忙，稍后再试。"
            code = "llm_timeout"
        else:
            message_text = "助手这边出了点问题，稍后再试。"
            code = "agent_failed"
        yield {"event": "error", "data": {"code": code, "message": message_text}}

    # 收尾不放在 finally 里：async generator 在 finally 中 yield 容易触发
    # "async generator ignored GeneratorExit"，把这些事件放在正常路径末尾。
    if total_tokens:
        agent_limits.record_tokens(user.user_no, total_tokens)
    while emitted_cards < len(ctx.cards):
        yield {"event": "card", "data": ctx.cards[emitted_cards]}
        emitted_cards += 1
    yield {
        "event": "done",
        "data": {
            "conversation_id": conversation_id,
            "message_id": f"m_{uuid.uuid4().hex[:10]}",
        },
    }
