"""五个工具的实现（对应设计文档 3.3）。

原则：**一律调用已有服务函数，不直连 Meilisearch、不自己拼权限 SQL。**
权限过滤只有一处实现（`document_search_service` / `task_access_service`），
agent 不可能绕过。
"""

import logging
import threading
from datetime import datetime, timedelta
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.config import settings
from app.exceptions import BusinessException
from app.models.task import TaskStatus, TranscribeTask, TaskType
from app.models.user import SysUser, UserType
from app.services import diagnosis_service, document_search_service
from app.services.agent.tool_registry import (
    SIGNED_IN_ROLES,
    STAFF_ROLES,
    ToolArgumentError,
    ToolContext,
    ToolDenied,
    ToolResult,
    ToolSpec,
    register,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------- 1. 找文档


class SearchDocumentsArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=100, description="搜索关键词或一句话描述")
    scope: Literal["all", "mine", "public"] = Field(
        default="all", description="all=全部可见内容，mine=只看我的，public=只看公开"
    )
    limit: int = Field(default=5, ge=1, le=5, description="返回条数，最多 5")


def _search_precheck(ctx: ToolContext, args: SearchDocumentsArgs) -> None:
    if args.scope == "mine" and ctx.user.user_type == UserType.GUEST:
        raise ToolDenied("游客还没有自己的文档，请先确认已登录")


def _search_handler(ctx: ToolContext, args: SearchDocumentsArgs) -> ToolResult:
    try:
        with ctx.session() as db:
            result = document_search_service.search_documents(
                db, args.query, viewer=ctx.user, page=1, page_size=max(args.limit, 5)
            )
    except document_search_service.SearchUnavailableError:
        return ToolResult(ok=False, summary="搜索服务暂时不可用，请让用户稍后再试。")

    items = result.get("items", [])[: args.limit]
    if args.scope == "mine":
        items = [item for item in items if item.get("is_mine")]
    elif args.scope == "public":
        items = [item for item in items if item.get("is_public")]

    if not items:
        return ToolResult(
            ok=True,
            summary=f"没有找到与「{args.query}」相关的文档。不要编造文档，如实告诉用户没找到。",
        )

    lines = [f"找到 {len(items)} 个相关结果（共 {result.get('total', len(items))} 条候选）："]
    cards = []
    for index, item in enumerate(items, 1):
        snippet = "".join(seg.get("text", "") for seg in item.get("snippet_segments", []))[:160]
        snippet = snippet.replace("\n", " ").strip()
        mine = "我的" if item.get("is_mine") else ("公开" if item.get("is_public") else "共享")
        lines.append(
            f"{index}. [{mine}] {item.get('title', '')}"
            + (f"（来自《{item['library_title']}》）" if item.get("library_title") else "")
            + (f"\n   片段：{snippet}" if snippet else "")
        )
        cards.append({
            "type": "document",
            "result_type": item.get("result_type"),
            "item_id": item.get("item_id"),
            "task_id": item.get("task_id"),
            "library_id": item.get("library_id"),
            "title": item.get("title"),
            "library_title": item.get("library_title") or "",
            "snippet": snippet,
            "is_public": bool(item.get("is_public")),
            "is_mine": bool(item.get("is_mine")),
            "snippet_segments": item.get("snippet_segments") or [],
            "title_segments": item.get("title_segments") or [],
        })

    card = {"type": "search_results", "query": args.query, "items": cards}
    ctx.push_card(card)
    return ToolResult(summary="\n".join(lines), card=card)


SEARCH_TOOL = register(ToolSpec(
    name="search_documents",
    description=(
        "按语义或关键词搜索文档与转写结果。用户想找某篇内容、回忆看过什么、"
        "问某个主题有没有相关资料时使用。支持'意思对但用词不同'的查询。"
    ),
    schema=SearchDocumentsArgs,
    handler=_search_handler,
    precheck=_search_precheck,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 2. 提交网址任务


VALID_ASR_MODELS = ("doubao_v2", "sensevoice")
ASR_LABELS = {"doubao_v2": "豆包 ASR", "sensevoice": "y2w ASR"}


def resolve_asr_model(user: SysUser, requested: Optional[str]) -> str:
    """解析本次任务使用的 ASR 引擎。

    优先级：模型显式指定 → 用户个人设置里的默认引擎 → 豆包。
    助手过去一律用豆包，即使用户在首页/个人设置里选的是 y2w ASR；这里必须跟随用户配置，
    否则助手提交的任务会静默用错引擎（额度倍率也差 10 倍）。
    """
    if requested in VALID_ASR_MODELS:
        return requested
    configured = getattr(user, "default_asr_model", None)
    if configured in VALID_ASR_MODELS:
        return configured
    return "doubao_v2"


class SubmitUrlArgs(BaseModel):
    url: str = Field(..., min_length=8, max_length=1024, description="视频网页地址，如 B 站链接")
    asr_model: Optional[Literal["doubao_v2", "sensevoice"]] = Field(
        default=None,
        description=(
            "转录引擎：doubao_v2 = 豆包云端（更准，额度倍率 1.0）/ "
            "sensevoice = y2w 本地（更快更省，倍率 0.1）。"
            "**不传则使用用户在个人设置里的默认引擎**，用户没特别要求时就别传。"
        ),
    )


def _submit_precheck(ctx: ToolContext, args: SubmitUrlArgs) -> None:
    from app.services.video_extractor_service import is_supported_url

    if not args.url.startswith(("http://", "https://")):
        raise ToolArgumentError("网址需要以 http:// 或 https:// 开头")
    if not is_supported_url(args.url):
        raise ToolArgumentError("目前只支持 Bilibili 视频链接（bilibili.com / b23.tv）")


def _submit_handler(ctx: ToolContext, args: SubmitUrlArgs) -> ToolResult:
    from app.services.task_service import create_task

    asr_model = resolve_asr_model(ctx.user, args.asr_model)
    try:
        from app.routers.task_router import _enforce_task_limits
        with ctx.session() as db:
            _enforce_task_limits(db, ctx.user, asr_model=asr_model)
    except BusinessException as exc:
        # 频控/配额/游客限制：转成人话，不要回吐 HTTP 语义
        return ToolResult(ok=False, summary=f"现在还不能提交：{exc.message}")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[agent] submit_url_task 限额检查异常: %s", exc)
        return ToolResult(ok=False, summary="提交前的检查失败了，请稍后再试。")

    try:
        placeholder = f"{settings.storage.upload_dir}/pending/url_agent"
        with ctx.session() as db:
            task = create_task(
                db=db,
                original_filename="pending_url_extract",
                file_path=placeholder,
                file_size=0,
                task_type=TaskType.URL,
                source_url=args.url,
                user_no=ctx.user.user_no,
                asr_model=asr_model,
            )
            task_id = task.task_id
            task_status = task.status.value
    except Exception as exc:  # noqa: BLE001
        logger.error("[agent] 创建 URL 任务失败: %s", exc, exc_info=True)
        return ToolResult(ok=False, summary="创建任务失败，请让用户稍后重试。")

    # 后台派发：工具跑在线程池里，没有运行中的事件循环，
    # 必须把协程投递回引擎所在的事件循环（run_coroutine_threadsafe）。
    import asyncio
    from app.services.task_service import run_transcribe_task

    try:
        loop = ctx.loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(run_transcribe_task(task_id), loop)
        else:  # 极端兜底：没有循环可用时另起一个
            threading.Thread(
                target=lambda: asyncio.run(run_transcribe_task(task_id)), daemon=True
            ).start()
    except Exception as exc:  # noqa: BLE001
        logger.error("[agent] 派发后台任务失败 %s: %s", task_id, exc)
        return ToolResult(ok=False, summary="任务已创建但后台派发失败，请让用户到任务列表重试。")
    logger.info("[agent] 已为用户 %s 创建 URL 任务 %s", ctx.user.user_no, task_id)

    card = {
        "type": "task",
        "task_id": task_id,
        "title": args.url,
        "status": task_status,
        "source_url": args.url,
    }
    ctx.push_card(card)
    return ToolResult(
        summary=(
            f"任务已创建，编号 {task_id}，使用 {ASR_LABELS.get(asr_model, asr_model)} 引擎，正在后台处理。"
            f"让用户可以在任务列表里看到进度，处理完成后可以查看转写结果。"
        ),
        card=card,
    )


SUBMIT_URL_TOOL = register(ToolSpec(
    name="submit_url_task",
    description=(
        "用户提供了视频网址（B 站链接）并想转成文字时使用。"
        "创建后系统会自动下载音频并转写。"
    ),
    schema=SubmitUrlArgs,
    handler=_submit_handler,
    precheck=_submit_precheck,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 3. 我的任务


class ListTasksArgs(BaseModel):
    status: Optional[Literal["pending", "processing", "completed", "failed"]] = Field(
        default=None, description="按状态筛选，不传则返回最近的"
    )
    limit: int = Field(default=5, ge=1, le=10)


def _list_tasks_handler(ctx: ToolContext, args: ListTasksArgs) -> ToolResult:
    if args.status and args.status not in {s.value for s in TaskStatus}:
        raise ToolArgumentError(f"无效的状态：{args.status}")
    with ctx.session() as db:
        query = db.query(TranscribeTask).filter(TranscribeTask.user_no == ctx.user.user_no)
        if args.status:
            query = query.filter(TranscribeTask.status == TaskStatus(args.status))
        rows = query.order_by(TranscribeTask.created_at.desc()).limit(args.limit).all()
        tasks = [
            {
                "task_id": row.task_id,
                "smart_title": row.smart_title,
                "original_filename": row.original_filename,
                "status": row.status,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "error_message": (row.error_message or "")[:200],
            }
            for row in rows
        ]

    if not tasks:
        return ToolResult(ok=True, summary="用户目前没有符合条件的转写任务。")

    labels = {
        TaskStatus.UPLOADING: "上传中", TaskStatus.PENDING: "等待处理",
        TaskStatus.QUEUED: "排队中", TaskStatus.PROCESSING: "转写中",
        TaskStatus.COMPLETED: "已完成", TaskStatus.FAILED: "失败",
    }
    lines = [f"用户最近的 {len(tasks)} 个任务（编号是完整的，可直接用于 diagnose_task）："]
    cards = []
    failed_ids = []
    for task in tasks:
        label = labels.get(task["status"], str(task["status"]))
        title = task["smart_title"] or task["original_filename"]
        # 编号必须给完整的：截断后模型拿不到能用于 diagnose_task 的编号，
        # 会退化成"让用户自己去复制完整编号"——这是工具的问题，不该甩给用户。
        line = f"- {title}（{label}，编号 {task['task_id']}）"
        if task["status"] == TaskStatus.FAILED:
            failed_ids.append(task["task_id"])
            excerpt = (task["error_message"] or "").strip().replace("\n", " ")
            line += f"\n  失败原因：{excerpt[:120] or '(无记录)'}"
        elif task["created_at"]:
            line += f"  创建于 {str(task['created_at'])[:16]}"
        lines.append(line)
        cards.append({
            "type": "task",
            "task_id": task["task_id"],
            "title": title,
            "status": task["status"].value if hasattr(task["status"], "value") else task["status"],
            "status_label": label,
            "created_at": task["created_at"],
            "error_message": task["error_message"],
        })
    if failed_ids:
        lines.append("")
        lines.append(
            "失败的任务可以直接用上面的完整编号调用 diagnose_task 看日志，"
            "不要要求用户自己复制编号。"
        )
    card = {"type": "task_list", "items": cards}
    ctx.push_card(card)
    return ToolResult(summary="\n".join(lines), card=card)


LIST_TASKS_TOOL = register(ToolSpec(
    name="list_my_tasks",
    description="查看当前用户自己的转写任务列表与状态。用户问'我的任务怎么样了'时使用。",
    schema=ListTasksArgs,
    handler=_list_tasks_handler,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 4. 诊断任务


class DiagnoseArgs(BaseModel):
    task_id: str = Field(..., min_length=6, max_length=64, description="任务编号")


def _diagnose_precheck(ctx: ToolContext, args: DiagnoseArgs) -> None:
    # 归属校验在 service 内部统一做（普通过户只能看自己，admin/top 可查任意）
    if not args.task_id.strip():
        raise ToolArgumentError("需要任务编号")


def _diagnose_handler(ctx: ToolContext, args: DiagnoseArgs) -> ToolResult:
    with ctx.session() as db:
        report = diagnosis_service.diagnose_task(db, ctx.user, args.task_id)
    if not report.get("ok"):
        return ToolResult(ok=False, summary=report.get("message", "诊断失败"))
    limit = settings.agent.limits.staff_max_tool_result_chars
    if not ctx.is_staff:
        limit = settings.agent.limits.user_max_tool_result_chars
    text = diagnosis_service.format_for_model(report, max_chars=limit)
    return ToolResult(summary=text)


DIAGNOSE_TOOL = register(ToolSpec(
    name="diagnose_task",
    description=(
        "诊断某个转写任务为什么失败或卡住。用户抱怨任务失败、一直转不完、"
        "不知道哪里出问题时使用。只需要任务编号（也接受前缀，如 y2w_8754c1e9），"
        "不需要其他信息。编号不确定时先调用 list_my_tasks 拿完整编号。"
    ),
    schema=DiagnoseArgs,
    handler=_diagnose_handler,
    precheck=_diagnose_precheck,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 5. 引导上传


class RequestUploadArgs(BaseModel):
    hint: str = Field(default="", max_length=200, description="一句提示，例如'请选择要转写的音视频文件'")


def _request_upload_handler(ctx: ToolContext, args: RequestUploadArgs) -> ToolResult:
    card = {
        "type": "upload",
        "hint": args.hint or "选择或拖入要转写的音视频文件",
        "accept": ",".join(
            settings.supported_formats.all_extensions
        ),
        "max_file_size_mb": settings.storage.max_file_size_mb,
        "chunk_size_mb": settings.storage.upload_chunk_size_mb,
        "asr_models": [
            {"value": "sensevoice", "label": "y2w ASR（额度×0.1，更快更省）"},
            {"value": "doubao_v2", "label": "豆包 ASR（额度×1.0，更准）"},
        ],
        "default_asr_model": resolve_asr_model(ctx.user, None),
    }
    ctx.push_card(card)
    return ToolResult(
        summary=(
            "已在对话里给用户展示上传卡片，用户从卡片里选择文件即可开始转写。"
            "不要自己描述上传步骤，简短说一句「在下面的卡片里选文件就行」即可。"
        ),
        card=card,
    )


REQUEST_UPLOAD_TOOL = register(ToolSpec(
    name="request_file_upload",
    description=(
        "用户想上传本地文件转写（文件在电脑上，不是网址）时使用。"
        "调用后前端会显示上传卡片，用户自己选文件。"
    ),
    schema=RequestUploadArgs,
    handler=_request_upload_handler,
    roles=SIGNED_IN_ROLES,
    interactive=True,
))
