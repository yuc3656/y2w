"""站内助手 API 路由。

`POST /api/agent/chat` 默认返回 `text/event-stream`（SSE）；
`?stream=false` 返回一次性 JSON，便于调试与兜底。
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.logging_context import user_no_var
from app.models.user import SysUser
from app.routers.auth_router import get_current_user_dep
from app.services import agent as agent_service
from app.services.agent import agent_limits
from app.services.agent.tool_registry import available_tools

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agent", tags=["站内助手"])


class ChatContext(BaseModel):
    page: Optional[str] = Field(default=None, max_length=200)
    task_id: Optional[str] = Field(default=None, max_length=64)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    context: ChatContext = ChatContext()


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/config", summary="助手可用性与额度")
async def agent_config(
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    limits = agent_limits.limits_for(user)
    return {
        "enabled": bool(settings.agent.enabled),
        "limits": {
            "max_input_chars": limits.max_input_chars,
            "daily_messages": limits.daily_messages,
            "max_tool_rounds": limits.max_tool_rounds,
        },
        "usage": agent_limits.usage_snapshot(user),
        "tools": [spec.name for spec in available_tools(user)],
    }


@router.post("/chat", summary="与站内助手对话（SSE）")
async def chat(
    payload: ChatRequest,
    stream: bool = Query(True, description="false 时返回一次性 JSON"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    user_no_var.set(str(user.user_no))
    logger.info(
        "assistant chat: user=%s len=%s conv=%s page=%s task=%s",
        user.user_no, len(payload.message), payload.conversation_id,
        payload.context.page, payload.context.task_id,
    )

    if not settings.agent.enabled:
        return JSONResponse(
            status_code=503,
            content={"detail": "助手功能尚未开启"},
        )

    generator = agent_service.stream_agent(
        db=db,
        user=user,
        message=payload.message,
        conversation_id=payload.conversation_id,
        page=payload.context.page,
        task_id=payload.context.task_id,
    )

    if not stream:
        events = []
        async for event in generator:
            events.append(event)
        return JSONResponse(content={"events": events})

    async def event_source():
        try:
            async for event in generator:
                yield _sse(event)
        except Exception as exc:  # noqa: BLE001 - 流已开始，只能发错误事件收尾
            logger.error("assistant stream failed: %s", exc, exc_info=True)
            yield _sse({"event": "error", "data": {"code": "stream_failed", "message": "助手连接中断"}})
            yield _sse({"event": "done", "data": {"message_id": "error"}})

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.delete("/conversations/{conversation_id}", summary="丢弃一个会话")
async def drop_conversation(
    conversation_id: str,
    user: SysUser = Depends(get_current_user_dep),
):
    dropped = agent_limits.drop_conversation(conversation_id)
    return {"dropped": dropped}
