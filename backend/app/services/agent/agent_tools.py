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
from sqlalchemy import or_

from app.config import settings
from app.exceptions import BusinessException
from app.models import feedback as feedback_models
from app.models.task import TaskStatus, TranscribeTask, TaskType
from app.models.user import SysUser, UserType
from app.services import diagnosis_service, document_search_service
from app.services.agent import feedback_draft
from app.services.agent.tool_registry import (
    SIGNED_IN_ROLES,
    STAFF_ROLES,
    ToolArgumentError,
    ToolContext,
    ToolDenied,
    ToolResult,
    ToolSpec,
    register,
    require_user_choice,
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


# ---------------------------------------------------------------- 3. 查我的任务


# 单次读正文的字符上限。做成常量而不是参数：省一份 schema，模型也不需要斟酌这个数。
CONTENT_CHUNK_CHARS = 3000


class QueryTasksArgs(BaseModel):
    # 参数描述一律写短：枚举值本身已经在 schema 里，重复解释等于每请求白付一遍 token。
    # 取值含义统一收在 ToolSpec.description 里说一次。
    op: Literal["list", "content", "history"] = Field(default="list", description="list/content/history")
    task_id: Optional[str] = Field(default=None, max_length=64, description="op=content 必填")
    kind: Literal["transcript", "optimized", "note"] = Field(default="transcript", description="读哪一份")
    offset: int = Field(default=0, ge=0, description="分段读的起点")
    status: Optional[Literal["pending", "processing", "completed", "failed"]] = Field(
        default=None, description="按状态筛选"
    )
    keyword: Optional[str] = Field(default=None, max_length=50, description="标题/文件名关键词")
    days: Optional[int] = Field(default=None, ge=1, le=365, description="最近 N 天")
    limit: int = Field(default=5, ge=1, le=10)


def _query_tasks_precheck(ctx: ToolContext, args: QueryTasksArgs) -> None:
    if args.op == "content":
        task_id = (args.task_id or "").strip()
        if not task_id:
            raise ToolArgumentError("op=content 需要 task_id（先用 op=list 拿到编号）")
        require_user_choice(ctx, task_id, action="读取正文")


def _query_tasks_list(ctx: ToolContext, args: QueryTasksArgs) -> ToolResult:
    if args.status and args.status not in {s.value for s in TaskStatus}:
        raise ToolArgumentError(f"无效的状态：{args.status}")
    with ctx.session() as db:
        query = db.query(TranscribeTask).filter(TranscribeTask.user_no == ctx.user.user_no)
        if args.status:
            query = query.filter(TranscribeTask.status == TaskStatus(args.status))
        if args.days:
            query = query.filter(TranscribeTask.created_at >= datetime.now() - timedelta(days=args.days))
        if args.keyword:
            pattern = f"%{args.keyword.strip()}%"
            query = query.filter(
                or_(TranscribeTask.smart_title.like(pattern), TranscribeTask.original_filename.like(pattern))
            )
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
        return ToolResult(ok=True, summary="用户目前没有符合条件的转写任务。如实告知，不要编造任务。")

    labels = {
        TaskStatus.UPLOADING: "上传中", TaskStatus.PENDING: "等待处理",
        TaskStatus.QUEUED: "排队中", TaskStatus.PROCESSING: "转写中",
        TaskStatus.COMPLETED: "已完成", TaskStatus.FAILED: "失败",
    }
    # 摘要刻意做短：失败原因只留一句钩子，完整证据交给 diagnose_task。
    lines = [f"用户最近的 {len(tasks)} 个任务（编号完整，可直接用于 diagnose_task 或 op=content）："]
    cards, failed_ids = [], []
    for task in tasks:
        label = labels.get(task["status"], str(task["status"]))
        title = task["smart_title"] or task["original_filename"]
        when = str(task["created_at"])[:16].replace("T", " ") if task["created_at"] else ""
        line = f"- 《{title}》（{label}{'，' + when if when else ''}，编号 {task['task_id']}）"
        if task["status"] == TaskStatus.FAILED:
            failed_ids.append(task["task_id"])
            excerpt = (task["error_message"] or "").strip().replace("\n", " ")[:40]
            if excerpt:
                line += f"\n  概略：{excerpt}"
        lines.append(line)
        cards.append({
            "type": "task",
            "task_id": task["task_id"],
            "title": title,
            "status": task["status"].value if hasattr(task["status"], "value") else task["status"],
            "status_label": label,
            "created_at": task["created_at"],
            "error_message": task["error_message"],
            "is_failed": task["status"] == TaskStatus.FAILED,
        })

    needs_selection = len(tasks) >= 2
    if needs_selection:
        ctx.offer_choice("task", [task["task_id"] for task in tasks], f"任务（共 {len(tasks)} 条候选）")
        lines.append("")
        lines.append(
            "⚠️ 这里有多个候选，用户没有指定是哪一个：**不要自己挑**，也**不要**挨个诊断。"
            "请用一两句话说明可以选，让用户点卡片里的任务；他选定后下一轮再继续。"
        )
        if failed_ids:
            lines.append(f"其中 {len(failed_ids)} 个是失败任务。")
    elif len(tasks) == 1:
        lines.append("只有一条，如果用户就是问它，可以直接继续。")

    card = {
        "type": "task_list",
        "title": f"最近 {len(tasks)} 个任务",
        "select": "single" if needs_selection else "none",
        "items": cards,
        "actions": [
            {"kind": "ask", "label": "仔细排查这个任务", "template": "帮我仔细排查任务 {task_id}", "requires": "selection"},
            {"kind": "ask", "label": "读一下这篇正文", "template": "读一下任务 {task_id} 的正文，讲讲主要讲了什么", "requires": "selection"},
            {"kind": "ask", "label": "重新转写这个任务", "template": "重试任务 {task_id}", "requires": "selection"},
        ],
    }
    ctx.push_card(card)
    return ToolResult(summary="\n".join(lines), card=card)


def _query_tasks_content(ctx: ToolContext, args: QueryTasksArgs) -> ToolResult:
    from pathlib import Path

    from fastapi import HTTPException

    from app.services.task_access_service import check_task_read_access

    task_id = (args.task_id or "").strip()
    with ctx.session() as db:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if task is None:
            return ToolResult(ok=False, summary="没找到这个任务，确认编号是否正确。")
        try:
            # 权限与站内其它入口共用这一个实现：所有者 / 管理员 / 公开库访客
            check_task_read_access(task, ctx.user, db, None)
        except HTTPException:
            return ToolResult(ok=False, summary="这个任务你无权访问。如实告知用户，不要猜测内容。")

        title = task.smart_title or task.original_filename or task_id
        status = task.status
        result_path = task.result_path
        if args.kind == "note":
            from app.services import note_service

            notes = note_service.get_notes(db, task_id, ctx.user.user_no) or []
            body = "\n\n".join(note.content for note in notes if note.content)
            label = "笔记"
        else:
            body = ""
            label = "原始转写" if args.kind == "transcript" else "优化文本"

    if args.kind != "note":
        if status != TaskStatus.COMPLETED:
            return ToolResult(ok=False, summary=f"这个任务还没完成（当前 {status.value}），没有正文可读。")
        if not result_path:
            return ToolResult(ok=False, summary="这个任务没有结果文件。")
        result_dir = Path(result_path)
        # 纵深防御：result_path 来自数据库，但仍然要确认它落在结果目录里
        try:
            if not result_dir.resolve().is_relative_to(settings.storage.result_dir.resolve()):
                logger.error("[agent] 拒绝读取结果目录之外的路径: %s", result_dir)
                return ToolResult(ok=False, summary="结果文件位置异常，已拒绝读取。")
        except OSError:
            return ToolResult(ok=False, summary="结果文件不存在。")
        if not result_dir.is_dir():
            return ToolResult(
                ok=False,
                summary="这个任务的结果文件已经不在了（老任务可能已被清理），没法读正文。"
                "可以如实告诉用户，并提示到任务详情页确认。",
            )

        candidates = (
            ("transcript_formatted.txt", "transcript.txt") if args.kind == "transcript" else ("optimized.txt",)
        )
        for name in candidates:
            candidate = result_dir / name
            if candidate.is_file():
                try:
                    body = candidate.read_text(encoding="utf-8", errors="replace")
                except OSError as exc:
                    logger.warning("[agent] 读取正文失败 %s: %s", candidate, exc)
                    continue
                break
        if not body:
            extra = "（这篇没有 AI 优化文本，可能没开优化）" if args.kind == "optimized" else ""
            return ToolResult(ok=False, summary=f"没读到{label}正文。{extra}")

    body = (body or "").strip()
    if not body:
        return ToolResult(ok=False, summary=f"《{title}》目前没有{label}内容。")

    total = len(body)
    start = min(args.offset, total)
    end = min(start + CONTENT_CHUNK_CHARS, total)
    chunk = body[start:end]
    head = f"《{title}》的{label}（全文 {total} 字，本次给出第 {start + 1}~{end} 字）"
    tail = ""
    if end < total:
        tail = (
            f"\n\n…后面还有 {total - end} 字。需要继续读就再调用一次本工具（op=content），"
            f"把 offset 设为 {end}。**不要**假设你没看到的部分写了什么。"
        )
    ctx.clear_choice()
    return ToolResult(summary=f"{head}\n\n{chunk}{tail}")


def _query_tasks_history(ctx: ToolContext, args: QueryTasksArgs) -> ToolResult:
    with ctx.session() as db:
        return _history_result(db, ctx, args)


def _history_result(db, ctx: ToolContext, args: QueryTasksArgs) -> ToolResult:
    from app.models.reading_history import ReadingHistory

    query = db.query(ReadingHistory).filter(ReadingHistory.user_no == ctx.user.user_no)
    if args.days:
        query = query.filter(ReadingHistory.last_read_at >= datetime.now() - timedelta(days=args.days))
    rows = query.order_by(ReadingHistory.last_read_at.desc()).limit(args.limit).all()

    keyword = (args.keyword or "").strip()
    if keyword:
        rows = [
            row for row in rows
            if keyword in (row.title_snapshot or "") or keyword in (row.task_id or "")
        ]
    if not rows:
        return ToolResult(ok=True, summary="没有符合条件的阅读记录。")

    lines = [f"用户最近读过 {len(rows)} 篇："]
    cards = []
    for row in rows:
        title = row.title_snapshot or row.task_id
        when = str(row.last_read_at)[:16].replace("T", " ") if row.last_read_at else ""
        lines.append(f"- 《{title}》（{when}，编号 {row.task_id}）")
        cards.append({
            "type": "task",
            "task_id": row.task_id,
            "title": title,
            "status_label": "读过",
            "created_at": when,
            "library_id": row.library_id,
            "item_id": row.item_id,
        })
    card = {"type": "task_list", "title": "最近阅读", "select": "none", "items": cards}
    ctx.push_card(card)
    return ToolResult(summary="\n".join(lines), card=card)


def _query_tasks_handler(ctx: ToolContext, args: QueryTasksArgs) -> ToolResult:
    if args.op == "content":
        return _query_tasks_content(ctx, args)
    if args.op == "history":
        return _query_tasks_history(ctx, args)
    return _query_tasks_list(ctx, args)


QUERY_TASKS_TOOL = register(ToolSpec(
    name="query_tasks",
    description=(
        "查用户自己的转写任务。op=list 列任务；op=content 读某篇正文（长文用 offset 续读）；"
        "op=history 查最近读过什么。"
        "\n**op=list 返回多条时会给出可勾选卡片并进入待选状态：不要替用户挑一条去读或诊断**，"
        "把选择交给用户；用户点名了具体任务时才直接 op=content。"
    ),
    schema=QueryTasksArgs,
    handler=_query_tasks_handler,
    precheck=_query_tasks_precheck,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 4. 诊断任务


class DiagnoseArgs(BaseModel):
    task_id: str = Field(..., min_length=6, max_length=64, description="任务编号")


def _diagnose_precheck(ctx: ToolContext, args: DiagnoseArgs) -> None:
    # 归属校验在 service 内部统一做（普通过户只能看自己，admin/top 可查任意）
    if not args.task_id.strip():
        raise ToolArgumentError("需要任务编号")
    # 刚给用户列了多选卡片、用户还没点选：不允许模型替他挑
    require_user_choice(ctx, args.task_id, action="排查")


def _diagnose_handler(ctx: ToolContext, args: DiagnoseArgs) -> ToolResult:
    with ctx.session() as db:
        report = diagnosis_service.diagnose_task(db, ctx.user, args.task_id)
    if not report.get("ok"):
        return ToolResult(ok=False, summary=report.get("message", "诊断失败"))
    limit = settings.agent.limits.staff_max_tool_result_chars
    if not ctx.is_staff:
        limit = settings.agent.limits.user_max_tool_result_chars
    text = diagnosis_service.format_for_model(report, max_chars=limit)
    # 诊断过了就不再处于"待选"状态
    ctx.clear_choice()
    return ToolResult(summary=text)


DIAGNOSE_TOOL = register(ToolSpec(
    name="diagnose_task",
    description=(
        "诊断某个转写任务为什么失败或卡住。用户抱怨任务失败、一直转不完时使用。"
        "只需要任务编号（也接受前缀，如 y2w_8754c1e9）。"
        "\n编号的来源：① 用户在消息或页面上下文里直接给了 → 直接用；"
        "② 没有给 → 先 list_my_tasks，然后**让用户在卡片里选一个**再诊断。"
        "**不要**从列表里自己挑几个逐个诊断，也不要一次性总结多条失败任务。"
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


# ---------------------------------------------------------------- 后台派发（公共）


def _dispatch_background(ctx: ToolContext, task_id: str) -> bool:
    """把 `run_transcribe_task` 投递到引擎所在的事件循环。

    工具跑在线程池里，线程内没有运行中的事件循环，`ensure_future` 会直接失败；
    必须 `run_coroutine_threadsafe` 投回主循环。
    """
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
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("[agent] 派发后台任务失败 %s: %s", task_id, exc, exc_info=True)
        return False


def _task_precheck(action: str):
    """给"需要任务编号"的工具生成 precheck：校验编号 + 待选状态硬拦。

    用工厂而不是就地写闭包：就地写会让多个工具共享同一个捕获变量
    （引擎里那条"五个工具全指向最后一个 spec"的坑来自同一类错误）。
    """
    def precheck(ctx: ToolContext, args) -> None:
        task_id = (getattr(args, "task_id", "") or "").strip()
        if not task_id:
            raise ToolArgumentError("需要任务编号")
        require_user_choice(ctx, task_id, action=action)

    return precheck


# ---------------------------------------------------------------- 6. 起草反馈


class DraftFeedbackArgs(BaseModel):
    category: Literal["task_failure", "bug", "suggestion", "question", "other"] = Field(
        ...,
        description=(
            "反馈类型：task_failure=任务转写失败；bug=功能异常；"
            "suggestion=功能建议/体验吐槽；question=使用疑问；other=其他"
        ),
    )
    title: str = Field(..., min_length=2, max_length=100, description="一句话概括问题或建议")
    content: str = Field(
        ..., min_length=2, max_length=1500,
        description="具体描述：发生了什么、你期望怎样。用用户的口吻写，不要替你用户编造细节",
    )
    related_task_id: Optional[str] = Field(
        default=None, max_length=64, description="如果与某个转写任务有关，填它的完整编号"
    )


def _draft_feedback_precheck(ctx: ToolContext, args: DraftFeedbackArgs) -> None:
    valid = {category.value for category in feedback_models.FeedbackCategory}
    if args.category not in valid:
        raise ToolArgumentError(f"无效的反馈类型：{args.category}")


def _draft_feedback_handler(ctx: ToolContext, args: DraftFeedbackArgs) -> ToolResult:
    related = (args.related_task_id or "").strip() or None
    if related:
        # 归属在起草阶段就校验：让模型立刻知道这个编号不属于用户，而不是等到用户点了确认
        with ctx.session() as db:
            task = db.query(TranscribeTask).filter(TranscribeTask.task_id == related).first()
        if task is None or (task.user_no != ctx.user.user_no and not ctx.is_staff):
            return ToolResult(ok=False, summary="找不到这个任务编号，请用 list_my_tasks 确认后再起草。")
        related = task.task_id

    draft = feedback_draft.create_draft(
        user_no=ctx.user.user_no,
        category=args.category,
        title=args.title.strip(),
        content=args.content.strip(),
        related_task_id=related,
    )
    card = draft.card()
    ctx.push_card(card)
    return ToolResult(
        summary=(
            f"反馈草稿已生成并展示为确认卡片（标题：{draft.title}）。"
            "**还没有提交**：必须由用户在卡片上点「确认提交反馈」才算提交。"
            "请用一句话请他确认，不要自己说已提交、也不要承诺处理时限。"
        ),
        card=card,
    )


DRAFT_FEEDBACK_TOOL = register(ToolSpec(
    name="draft_feedback",
    description=(
        "把用户的问题或建议整理成一条反馈草稿，前端会显示带确认按钮的卡片。"
        "使用场景：① 用户明确想提建议/反馈问题；② 你查不到原因、或判断这是产品本身的问题。"
        "**直接起草，不要先问'要不要我帮你反馈'再等一轮**——草稿不会提交，卡片上有'我再改改'。"
        "**这个工具不会提交**：提交由用户点卡片上的按钮完成，你无法代替。"
    ),
    schema=DraftFeedbackArgs,
    handler=_draft_feedback_handler,
    precheck=_draft_feedback_precheck,
    roles=SIGNED_IN_ROLES,
    interactive=True,
))


# ---------------------------------------------------------------- 7. 重试任务


class RetryTaskArgs(BaseModel):
    task_id: str = Field(..., min_length=6, max_length=64, description="要重试的失败任务编号")


def _retry_task_precheck(ctx: ToolContext, args: RetryTaskArgs) -> None:
    if not args.task_id.strip():
        raise ToolArgumentError("需要任务编号")
    require_user_choice(ctx, args.task_id, action="重试")


def _retry_task_handler(ctx: ToolContext, args: RetryTaskArgs) -> ToolResult:
    from app.services.task_service import reset_task_for_retry

    with ctx.session() as db:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == args.task_id.strip()).first()
        if task is None or (task.user_no != ctx.user.user_no and not ctx.is_staff):
            return ToolResult(ok=False, summary="没找到这个任务，确认编号是否正确。")
        if task.status != TaskStatus.FAILED:
            return ToolResult(
                ok=False,
                summary=f"这个任务当前状态是 {task.status.value}，只有失败的任务能重试。",
            )
        try:
            reset_task_for_retry(db, task.task_id)
        except ValueError as exc:
            return ToolResult(ok=False, summary=f"无法重试：{exc}")

    if not _dispatch_background(ctx, args.task_id.strip()):
        return ToolResult(ok=False, summary="任务已重置但后台派发失败，请让用户到任务列表里手动重试。")

    ctx.clear_choice()
    card = {"type": "task", "task_id": args.task_id.strip(), "title": "重试中", "status": "pending"}
    ctx.push_card(card)
    return ToolResult(
        summary=f"已重新提交任务 {args.task_id.strip()}，状态回到等待处理，稍后可以再看进度。",
        card=card,
    )


RETRY_TASK_TOOL = register(ToolSpec(
    name="retry_task",
    description=(
        "重新跑一次失败的任务（只对失败状态有效）。用户说'再试一次''重跑'时使用。"
        "任务编号来源同 diagnose_task：用户没指明就先 list_my_tasks 并让他选。"
    ),
    schema=RetryTaskArgs,
    handler=_retry_task_handler,
    precheck=_retry_task_precheck,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 8. 我的额度


class QuotaArgs(BaseModel):
    pass


def _quota_handler(ctx: ToolContext, args: QuotaArgs) -> ToolResult:
    from app.services.quota_service import get_quota_info

    with ctx.session() as db:
        info = get_quota_info(db, ctx.user.user_no)

    if info.get("unlimited"):
        summary = "该用户的转写额度不限量（TOP 账号或已设为不限）。"
        card = {"type": "quota", "unlimited": True, "text": "转写额度不限量"}
    else:
        remaining = int(info.get("remaining_seconds") or 0)
        total = int(info.get("total_seconds") or 0)
        used = int(info.get("used_seconds") or 0)
        summary = (
            f"本月额度：共 {total // 3600} 小时，已用 {used // 60} 分钟，"
            f"剩余 {remaining // 60} 分钟。额度每月 1 日刷新。"
        )
        card = {
            "type": "quota",
            "unlimited": False,
            "total_seconds": total,
            "used_seconds": used,
            "remaining_seconds": remaining,
            "text": f"剩余 {remaining // 60} 分钟 / 共 {total // 3600} 小时",
        }
    ctx.push_card(card)
    return ToolResult(summary=summary, card=card)


QUOTA_TOOL = register(ToolSpec(
    name="get_my_quota",
    description="查询用户自己的转写额度（本月总量、已用、剩余）。用户问'我还能转多少''额度还有吗'时使用。",
    schema=QuotaArgs,
    handler=_quota_handler,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 9. 导出结果


EXPORT_FORMATS = [
    ("txt", "纯文本"),
    ("optimized", "优化文本"),
    ("srt", "字幕 SRT"),
    ("md", "Markdown"),
    ("json", "JSON"),
    ("note", "笔记"),
]


class ExportArgs(BaseModel):
    task_id: str = Field(..., min_length=6, max_length=64, description="已完成的转写任务编号")
    formats: Optional[list[Literal["txt", "optimized", "srt", "md", "json", "note"]]] = Field(
        default=None, description="需要哪些格式，不传则给全部可用的"
    )


def _export_precheck(ctx: ToolContext, args: ExportArgs) -> None:
    if not args.task_id.strip():
        raise ToolArgumentError("需要任务编号")
    require_user_choice(ctx, args.task_id, action="导出")


def _export_handler(ctx: ToolContext, args: ExportArgs) -> ToolResult:
    task_id = args.task_id.strip()
    with ctx.session() as db:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if task is None or (task.user_no != ctx.user.user_no and not ctx.is_staff):
            return ToolResult(ok=False, summary="没找到这个任务，确认编号是否正确。")
        if task.status != TaskStatus.COMPLETED:
            return ToolResult(
                ok=False,
                summary=f"这个任务还没有完成（当前 {task.status.value}），暂时没有可导出的结果。",
            )
        title = task.smart_title or task.original_filename or task_id

    wanted = set(args.formats or [key for key, _ in EXPORT_FORMATS])
    links = [
        {
            "format": key,
            "label": label,
            "url": f"/api/tasks/{task_id}/download/{key}",
        }
        for key, label in EXPORT_FORMATS
        if key in wanted
    ]
    card = {"type": "downloads", "task_id": task_id, "title": title, "items": links}
    ctx.push_card(card)
    ctx.clear_choice()
    return ToolResult(
        summary=(
            f"《{title}》已完成的导出格式已列在卡片上（{len(links)} 种），"
            "用户点卡片里的按钮就会直接下载。不要自己贴网址，也不要描述导出步骤。"
        ),
        card=card,
    )


EXPORT_TOOL = register(ToolSpec(
    name="export_result",
    description=(
        "给用户列出某个已完成任务的导出下载（纯文本/优化文本/SRT/Markdown/JSON/笔记）。"
        "用户说'导出''下载转写结果''要字幕文件'时使用。"
    ),
    schema=ExportArgs,
    handler=_export_handler,
    precheck=_export_precheck,
    roles=SIGNED_IN_ROLES,
    interactive=True,
))




# ---------------------------------------------------------------- 8. 改我的设置


THEME_LABELS = {
    "night": "暗夜（纯黑+绿）",
    "graphite": "石墨（中性深灰）",
    "read": "阅读（暖米纸）",
    "eyecare": "护眼（豆沙绿）",
    "light": "亮白",
}
READING_FONT_STEPS = (14, 16, 18, 20, 22, 24, 28)

# 工具参数 → 用户配置表的键 + 中文名。
# **只开放白名单**：/user/config/{key} 本身对 key 和 value 都不校验，
# 直接给模型等于开放一个无 schema 的任意状态写入口。
SETTING_KEYS = {
    "theme": ("theme", "主题"),
    "reading_font": ("note_read_font", "阅读字号"),
    "reading_align": ("note_read_align", "段落对齐"),
    "reading_width": ("note_read_width", "行宽"),
}


class UpdateSettingsArgs(BaseModel):
    # 同 query_tasks：枚举在 schema 里，含义统一在 ToolSpec.description 里说一次。
    #
    # 刻意**不**收录"工具栏收起""侧栏贴边"这类纯 UI 微调：它们是布尔/二值开关，
    # 每个都要占一百多字符的 schema，而用户几乎不会用嘴说"把阅读栏挪到左边"——
    # 在界面上点一下比描述一次更省事。工具只收"用嘴说比动手快"的项。
    theme: Optional[Literal["night", "graphite", "read", "eyecare", "light"]] = Field(
        default=None, description="界面主题"
    )
    reading_font: Optional[Literal[14, 16, 18, 20, 22, 24, 28]] = Field(
        default=None, description="阅读字号"
    )
    reading_align: Optional[Literal["left", "center", "right"]] = Field(
        default=None, description="段落对齐"
    )
    reading_width: Optional[Literal["wide", "medium", "narrow"]] = Field(
        default=None, description="行宽"
    )
    default_asr_model: Optional[Literal["doubao_v2", "sensevoice"]] = Field(
        default=None, description="默认转录引擎"
    )
    display_name: Optional[str] = Field(
        default=None, min_length=1, max_length=20, description="昵称"
    )


def _settings_precheck(ctx: ToolContext, args: UpdateSettingsArgs) -> None:
    if not any(
        value is not None
        for value in (
            args.theme, args.reading_font, args.reading_align, args.reading_width,
            args.default_asr_model, args.display_name,
        )
    ):
        raise ToolArgumentError("没有要修改的项。请先问清用户想改哪一项，再调用本工具")


def _settings_handler(ctx: ToolContext, args: UpdateSettingsArgs) -> ToolResult:
    from app.models.user_config import UserConfig
    from app.services.auth_service import update_display_name

    changes = []          # 给卡片用的 [{key, label, from, to}]
    config_writes = {}    # UserConfig key -> 字符串值（前端存的都是字符串）
    client_apply = {}     # 让前端当场生效的补丁

    payload = args.model_dump(exclude_none=True)
    for field, (remote_key, label) in SETTING_KEYS.items():
        if field not in payload:
            continue
        value = payload[field]
        # 布尔统一存成 "true"/"false"，与前端 setNoteReading / HomeView 写法保持一致
        config_writes[remote_key] = "true" if value is True else ("false" if value is False else str(value))
        shown = value
        if field == "reading_toolbar_collapsed":
            shown = "已收起" if value else "展开"
        elif field == "upload_acceleration":
            shown = "开启" if value else "关闭"
        elif field == "theme":
            shown = THEME_LABELS.get(value, value)
        changes.append({"key": remote_key, "label": label, "to": shown})

    if args.theme:
        client_apply["theme"] = args.theme
    reading_patch = {}
    if args.reading_font is not None:
        reading_patch["font"] = args.reading_font
    if args.reading_align:
        reading_patch["align"] = args.reading_align
    if args.reading_width:
        reading_patch["width"] = args.reading_width
    if reading_patch:
        client_apply["noteReading"] = reading_patch

    with ctx.session() as db:
        for remote_key, value in config_writes.items():
            row = (
                db.query(UserConfig)
                .filter(UserConfig.user_no == ctx.user.user_no, UserConfig.config_key == remote_key)
                .first()
            )
            if row:
                if row.config_value != value:      # 值没变就别谎称"已改成"
                    row.config_value = value
                else:
                    # 已经就是这个值：从 changes 里撤掉
                    changes = [item for item in changes if item["key"] != remote_key]
            else:
                db.add(UserConfig(user_no=ctx.user.user_no, config_key=remote_key, config_value=value))
        db.commit()

        # 全程用**本会话内**的 user 实例：ctx.user 挂在请求级 session 上，
        # 拿它去 refresh 会抛 "Instance is not persistent within this Session"
        # （update_display_name 内部就 refresh）。实测踩过。
        user_row = db.query(SysUser).filter(SysUser.user_no == ctx.user.user_no).first()

        if args.default_asr_model:
            before = user_row.default_asr_model
            user_row.default_asr_model = args.default_asr_model
            db.commit()
            # 顺手把上下文里的 user 同步一下，避免同一次运行内 resolve_asr_model 读到旧值
            ctx.user.default_asr_model = args.default_asr_model
            if before != args.default_asr_model:
                changes.append({
                    "key": "default_asr_model",
                    "label": "默认转录引擎",
                    "to": ASR_LABELS.get(args.default_asr_model, args.default_asr_model),
                })

        if args.display_name:
            name = args.display_name.strip()
            if not name:
                return ToolResult(ok=False, summary="昵称不能为空。")
            before = user_row.display_name
            update_display_name(db, user_row, name)
            ctx.user.display_name = name
            if before != name:
                changes.append({"key": "display_name", "label": "昵称", "to": name})

    if not changes:
        return ToolResult(ok=True, summary="这些设置本来就是这个值，没有变化。不用告诉用户改了什么。")

    changed_text = "、".join(f"{item['label']}→{item['to']}" for item in changes)
    card = {
        "type": "settings",
        "changes": changes,
        "client_apply": client_apply,
        "title": "已更新设置",
    }
    ctx.push_card(card)
    return ToolResult(
        summary=(
            f"已帮用户改成：{changed_text}。"
            "改动已经生效并写入账号（跨设备同步）。卡片会自动在前端应用样式，"
            "你不需要再描述怎么手动改。"
        ),
        card=card,
    )


UPDATE_SETTINGS_TOOL = register(ToolSpec(
    name="update_my_settings",
    description=(
        "修改用户自己的偏好设置。主题取值 night / graphite / read / eyecare / light"
        "（分别对应暗夜、石墨、阅读、护眼、亮白）；阅读字号 14~28；"
        "引擎 doubao_v2=豆包更准(额度×1.0)，sensevoice=本地更快更省(×0.1)。"
        "用户说换主题、字小点、默认用本地引擎、改昵称时使用。"
        "\n只传要改的项；用户没说清具体值就先问一句。不要改他人的设置、工单、额度或账号状态。"
    ),
    schema=UpdateSettingsArgs,
    handler=_settings_handler,
    precheck=_settings_precheck,
    roles=SIGNED_IN_ROLES,
    interactive=True,
))


# ---------------------------------------------------------------- 9. 我的文档库


class QueryLibraryArgs(BaseModel):
    scope: Literal["mine", "bookmarks", "shared"] = Field(
        default="mine",
        description="mine=我建的库；bookmarks=我收藏的库；shared=站内公开共享的库",
    )
    lib_id: Optional[int] = Field(
        default=None, ge=1, description="传了就返回这个库的详情和库内文档列表"
    )
    keyword: Optional[str] = Field(default=None, max_length=50, description="按库名/描述关键词过滤")
    limit: int = Field(default=5, ge=1, le=20)


def _library_handler(ctx: ToolContext, args: QueryLibraryArgs) -> ToolResult:
    from fastapi import HTTPException

    from app.services import document_service

    with ctx.session() as db:
        if args.lib_id:
            try:
                detail = document_service.get_library_detail(
                    db, args.lib_id, ctx.user.user_no, ctx.is_staff
                )
                items = document_service.list_items(
                    db, args.lib_id, ctx.user.user_no, page=1,
                    page_size=min(args.limit, 20), sort_by="created", is_staff=ctx.is_staff,
                )
            except HTTPException as exc:
                return ToolResult(ok=False, summary=f"读不到这个文档库：{exc.detail}")
            except BusinessException as exc:
                return ToolResult(ok=False, summary=f"读不到这个文档库：{exc.message}")

            if detail.get("deleted"):
                return ToolResult(ok=False, summary=f"这个文档库已被作者删除（{detail.get('title')}）。")
            entries = items.get("items") or []
            lines = [f"文档库《{detail.get('title')}》（共 {items.get('total', len(entries))} 篇）："]
            cards = []
            for index, item in enumerate(entries, 1):
                title = item.get("title") or item.get("custom_title") or item.get("task_id")
                lines.append(f"{index}. {title}（task_id {item.get('task_id')}）")
                cards.append({
                    "type": "library_item",
                    "library_id": args.lib_id,
                    "item_id": item.get("id"),
                    "task_id": item.get("task_id"),
                    "title": title,
                })
            if not entries:
                lines.append("（这个库还是空的）")
            card = {
                "type": "library_detail",
                "library_id": args.lib_id,
                "title": detail.get("title"),
                "doc_count": items.get("total", 0),
                "items": cards,
            }
            ctx.push_card(card)
            return ToolResult(summary="\n".join(lines), card=card)

        try:
            if args.scope == "bookmarks":
                result = document_service.list_bookmarks(db, ctx.user.user_no, 1, min(args.limit, 20))
                heading = "用户收藏的文档库"
            elif args.scope == "shared":
                if args.keyword:
                    result = document_service.search_libraries(db, args.keyword, 1, min(args.limit, 20))
                else:
                    result = document_service.list_shared_libraries(db, 1, min(args.limit, 20), "created")
                heading = "站内共享文档库"
            else:
                result = document_service.list_my_libraries(db, ctx.user.user_no, 1, min(args.limit, 20), "created")
                heading = "用户自己的文档库"
        except HTTPException as exc:
            return ToolResult(ok=False, summary=f"查询失败：{exc.detail}")

    entries = result.get("items") or []
    if args.keyword and args.scope != "shared":
        entries = [item for item in entries if args.keyword in (item.get("title") or "")]
    if not entries:
        return ToolResult(ok=True, summary=f"{heading}：没有符合条件的结果。如实告知即可。")

    lines = [f"{heading}（共 {result.get('total', len(entries))} 个）："]
    cards = []
    for index, item in enumerate(entries, 1):
        if item.get("deleted"):
            lines.append(f"{index}. {item.get('title')}（已删除）")
            continue
        desc = (item.get("description") or "").replace("\n", " ")[:60]
        lines.append(
            f"{index}. 《{item.get('title')}》（{item.get('doc_count', 0)} 篇"
            f"{'，公开' if item.get('is_public') else '，私有'}，lib_id {item.get('id')}）"
            + (f"\n   简介：{desc}" if desc else "")
        )
        cards.append({
            "type": "library",
            "library_id": item.get("id"),
            "title": item.get("title"),
            "doc_count": item.get("doc_count", 0),
            "is_public": bool(item.get("is_public")),
            "description": desc,
        })
    card = {"type": "library_list", "title": heading, "scope": args.scope, "items": cards}
    ctx.push_card(card)
    return ToolResult(
        summary="\n".join(lines) + "\n\n要看某个库里有哪些文档，用 lib_id 再调一次本工具。",
        card=card,
    )


QUERY_LIBRARY_TOOL = register(ToolSpec(
    name="query_my_library",
    description=(
        "查文档库：scope=mine 我建的库、bookmarks 我收藏的库、shared 站内共享库；"
        "传 lib_id 则返回该库详情与库内文档清单。只读。"
        "用户问'我有哪些文集''我收藏了什么''那个库里有什么'时使用。"
        "**不能**创建/编辑/删除文档库（那需要人机验证和封面文件，只能引导用户去页面操作）。"
    ),
    schema=QueryLibraryArgs,
    handler=_library_handler,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 10. 我的反馈


class QueryFeedbackArgs(BaseModel):
    feedback_no: Optional[str] = Field(
        default=None, max_length=32, description="传了就返回这条反馈的详情与对话消息"
    )
    after_id: int = Field(default=0, ge=0, description="只取 id 大于它的消息（增量拉取）")
    category: Optional[Literal["task_failure", "bug", "suggestion", "question", "other"]] = Field(
        default=None, description="按类型筛选"
    )
    keyword: Optional[str] = Field(default=None, max_length=50, description="按标题/编号/关联任务号过滤")
    unread_only: bool = Field(default=False, description="只看有未读回复的")
    limit: int = Field(default=5, ge=1, le=20)


FEEDBACK_CATEGORY_LABELS = {
    "task_failure": "任务失败", "bug": "功能异常", "suggestion": "功能建议",
    "question": "使用咨询", "other": "其他",
}
FEEDBACK_STATUS_LABELS = {
    "WAITING_ADMIN": "等管理员处理", "WAITING_USER": "等用户回复", "RESOLVED": "已解决",
}


def _feedback_query_handler(ctx: ToolContext, args: QueryFeedbackArgs) -> ToolResult:
    from fastapi import HTTPException

    from app.services import feedback_service

    with ctx.session() as db:
        if args.feedback_no:
            try:
                feedback = feedback_service.get_feedback_for_user(db, args.feedback_no.strip(), ctx.user)
            except HTTPException:
                return ToolResult(ok=False, summary="找不到这条反馈，确认编号是否正确（形如 FB20261202XXXXXXXX）。")
            messages = (
                db.query(feedback_service.FeedbackMessage)
                .filter(
                    feedback_service.FeedbackMessage.feedback_id == feedback.id,
                    feedback_service.FeedbackMessage.id > args.after_id,
                )
                .order_by(feedback_service.FeedbackMessage.id.asc())
                .limit(30)
                .all()
            )
            serialized = feedback_service.serialize_messages(db, messages, feedback.feedback_no)
            head = feedback_service.serialize_feedback(db, feedback, ctx.user)
            lines = [
                f"反馈《{head['title']}》（{head['feedback_no']}，"
                f"{FEEDBACK_CATEGORY_LABELS.get(head['category'], head['category'])}，"
                f"{FEEDBACK_STATUS_LABELS.get(head['status'], head['status'])}）",
            ]
            if head.get("related_task_id"):
                lines.append(f"关联任务：{head['related_task_id']}")
            for msg in serialized:
                who = "管理员" if msg.get("sender_type") == "ADMIN" else "用户"
                content = (msg.get("content") or "").replace("\n", " ")[:300]
                lines.append(f"- {who}：{content}")
            if not serialized:
                lines.append("（这段区间内没有新消息）")
            card = {
                "type": "feedback_detail",
                "feedback_no": head["feedback_no"],
                "title": head["title"],
                "status": head["status"],
                "status_label": FEEDBACK_STATUS_LABELS.get(head["status"], head["status"]),
                "category_label": FEEDBACK_CATEGORY_LABELS.get(head["category"], head["category"]),
                "messages": serialized,
            }
            ctx.push_card(card)
            return ToolResult(summary="\n".join(lines), card=card)

        result = feedback_service.list_feedback_for_user(
            db, ctx.user, page=1, page_size=min(args.limit, 20),
            category=args.category, keyword=args.keyword,
        )
        items = result.get("items") or []
        if args.unread_only:
            items = [item for item in items if item.get("unread_count")]
        unread_total = feedback_service.total_unread_count(db, ctx.user)

    if not items:
        suffix = f"（当前未读 {unread_total} 条）" if unread_total else ""
        return ToolResult(ok=True, summary=f"没有符合条件的反馈。{suffix}")

    lines = [f"用户的反馈（共 {result.get('total', len(items))} 条，未读 {unread_total} 条）："]
    cards = []
    for index, item in enumerate(items, 1):
        status = FEEDBACK_STATUS_LABELS.get(item["status"], item["status"])
        unread = f"，{item['unread_count']} 条未读" if item.get("unread_count") else ""
        lines.append(
            f"{index}. 《{item['title']}》（{item['feedback_no']}，"
            f"{FEEDBACK_CATEGORY_LABELS.get(item['category'], item['category'])}，{status}{unread}）"
        )
        cards.append({
            "type": "feedback",
            "feedback_no": item["feedback_no"],
            "title": item["title"],
            "status": item["status"],
            "status_label": status,
            "category_label": FEEDBACK_CATEGORY_LABELS.get(item["category"], item["category"]),
            "unread_count": item.get("unread_count") or 0,
            "last_message_at": item.get("last_message_at"),
        })
    card = {"type": "feedback_list", "title": "我的反馈", "items": cards, "unread_total": unread_total}
    ctx.push_card(card)
    return ToolResult(
        summary="\n".join(lines) + "\n\n要看某条反馈的对话，用它的编号再调一次本工具。",
        card=card,
    )


QUERY_FEEDBACK_TOOL = register(ToolSpec(
    name="query_my_feedback",
    description=(
        "查用户自己提交过的反馈：列表（可按类型/关键词/未读筛选），或传编号看某条的详情与对话消息。只读。"
        "用户问'我提的反馈有回复了吗''管理员怎么说的'时使用。"
        "**不能**替用户回复反馈（那是对外正式沟通，只能引导用户到反馈中心自己写）。"
    ),
    schema=QueryFeedbackArgs,
    handler=_feedback_query_handler,
    roles=SIGNED_IN_ROLES,
))


# ---------------------------------------------------------------- 11. 任务笔记


class ManageNoteArgs(BaseModel):
    action: Literal["list", "append"] = Field(..., description="list=看已有笔记；append=追加一篇新笔记")
    task_id: str = Field(..., min_length=6, max_length=64, description="任务编号")
    content: Optional[str] = Field(
        default=None, max_length=4000,
        description="action=append 时的笔记正文（Markdown）。把总结、要点、结论写在这里",
    )


def _note_precheck(ctx: ToolContext, args: ManageNoteArgs) -> None:
    if args.action == "append" and not (args.content or "").strip():
        raise ToolArgumentError("action=append 需要 content（笔记正文）")
    require_user_choice(ctx, args.task_id, action="记笔记")


def _note_handler(ctx: ToolContext, args: ManageNoteArgs) -> ToolResult:
    from fastapi import HTTPException

    from app.services import note_service
    from app.services.note_service import NoteLimitExceededError

    task_id = args.task_id.strip()
    with ctx.session() as db:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if task is None:
            return ToolResult(ok=False, summary="没找到这个任务，确认编号是否正确。")
        # 笔记是归属数据：只有任务所有者能写（管理员也不自动越权，与 check_task_owner 一致）
        if task.user_no != ctx.user.user_no:
            return ToolResult(ok=False, summary="只能给属于自己的任务记笔记。")

        if args.action == "append":
            try:
                note = note_service.create_note(
                    db, task_id, args.content.strip(), task_user_no=task.user_no
                )
            except NoteLimitExceededError as exc:
                return ToolResult(ok=False, summary=f"记不了：{exc}")
            except BusinessException as exc:
                return ToolResult(ok=False, summary=f"记不了：{exc.message}")
            ctx.clear_choice()
            card = {
                "type": "note",
                "task_id": task_id,
                "note_id": note.id,
                "title": task.smart_title or task.original_filename or task_id,
                "excerpt": args.content.strip()[:180],
            }
            ctx.push_card(card)
            return ToolResult(
                summary=(
                    f"已在《{card['title']}》下追加一篇笔记（note_id {note.id}）。"
                    "用户可以在任务详情页的笔记面板里看到并继续编辑。"
                ),
                card=card,
            )

        notes = note_service.get_notes(db, task_id, ctx.user.user_no) or []
        title = task.smart_title or task.original_filename or task_id

    if not notes:
        return ToolResult(ok=True, summary=f"《{title}》下还没有笔记。需要的话可以用 action=append 写一篇。")
    lines = [f"《{title}》下共 {len(notes)} 篇笔记："]
    cards = []
    for index, note in enumerate(notes, 1):
        plain = (note.content or "").replace("\n", " ").strip()
        lines.append(f"{index}. （note_id {note.id}，{len(note.content or '')} 字）{plain[:60]}")
        cards.append({
            "type": "note",
            "task_id": task_id,
            "note_id": note.id,
            "title": title,
            "excerpt": plain[:180],
        })
    card = {"type": "note_list", "task_id": task_id, "title": title, "items": cards}
    ctx.push_card(card)
    return ToolResult(
        summary="\n".join(lines) + "\n\n要看某篇笔记全文，用 op=content + kind=note（query_tasks）读取。",
        card=card,
    )


MANAGE_NOTE_TOOL = register(ToolSpec(
    name="manage_note",
    description=(
        "任务笔记：action=list 看这个任务已有的笔记，action=append 追加一篇新笔记（Markdown）。"
        "用户说'记一下''把要点存成笔记''我之前的笔记呢'时使用。"
        "**只能追加，不能改写或删除**用户已有的笔记——要改让他自己到笔记面板改。"
    ),
    schema=ManageNoteArgs,
    handler=_note_handler,
    precheck=_note_precheck,
    roles=SIGNED_IN_ROLES,
))
