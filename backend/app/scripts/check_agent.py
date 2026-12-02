"""站内助手的准入闸门 —— 工具选择与治理约束的回归检查。

**为什么需要它**：`npm run verify:ui` 守住的是前端渲染，守不住"助手该调哪个工具"。
而助手的"丝滑度"恰恰全在这个层面退化：工具描述改一句话、提示词加一段，
就可能让它在用户没指明任务时自己去挑、或者在能帮忙的时候改口拒绝——
这类退化不会让任何构建失败，只会让 token 翻倍、体验变差。

两种模式：

    python -m app.scripts.check_agent            # 静态检查（不花钱、秒级，随时可跑）
    python -m app.scripts.check_agent --live      # 真调 LLM，断言工具选择（约 5k token）

静态检查覆盖：
  1. 注册表与引擎 registrar 是否一一对应（漏了会导致工具根本没挂到模型上）
  2. 工具总数上限（防止"把 86 个端点都变成工具"的回潮）
  3. 工具描述是否写清了"什么时候用"（模型选错的常见根源是描述含糊）
  4. **待选硬拦是否生效**：`list_my_tasks` 摆了多条候选后，
     `diagnose_task` / `retry_task` / `export_result` / `get_task_content`
     针对候选里某一项必须被 `ToolDenied` 挡住
  5. `draft_feedback` **不得写库**（反馈只能由用户点确认后由接口写入）
  6. 系统提示词必须包含澄清优先与反馈路由两条规则

`--live` 覆盖：
  7. 模糊请求 → 先列任务、**不**自行诊断
  8. 明确的检索请求 → 用 search_documents
  9. 提建议 → 用 draft_feedback
 10. 无关请求 → 不调用任何工具
"""

import argparse
import asyncio
import logging
import sys
import types

logging.disable(logging.CRITICAL)

from app.config import settings
from app.models.user import UserType
from app.services.agent import agent_tools  # noqa: F401  触发工具注册
from app.services.agent.agent_prompts import SYSTEM_PROMPT
from app.services.agent.engine import _REGISTRARS, stream_agent
from app.services.agent.tool_registry import (
    ToolContext,
    ToolDenied,
    available_tools,
    get_registry,
    require_user_choice,
)

MAX_TOOLS = 10        # 超过这个数，工具选择准确率会明显下降，而且每次请求都要重发 schema
TASK_PREGUARDED = {   # 这些工具作用在"某一条任务"上，必须过待选硬拦
    "diagnose_task": "y2w_aaaaaaaaaaaa1111",
    "retry_task": "y2w_aaaaaaaaaaaa1111",
    "export_result": "y2w_aaaaaaaaaaaa1111",
    "get_task_content": "y2w_aaaaaaaaaaaa1111",
}

_passed = 0
_failed = []


def check(label: str, ok: bool, detail: str = "") -> None:
    global _passed
    if ok:
        _passed += 1
        print(f"  ✓ {label}")
    else:
        _failed.append(f"{label}{' — ' + detail if detail else ''}")
        print(f"  ✗ {label}{' — ' + detail if detail else ''}")


def _stub_ctx(pending: bool = False) -> ToolContext:
    user = types.SimpleNamespace(user_no=1, user_type=UserType.USER, username="probe")
    ctx = ToolContext(session_factory=lambda: None, user=user)
    if pending:
        ctx.offer_choice("task", ["y2w_aaaaaaaaaaaa1111", "y2w_bbbbbbbbbbbb2222"], "任务（共 2 条候选）")
    return ctx


# ------------------------------------------------------------------ 静态


def static_checks() -> None:
    registry = get_registry()
    user = types.SimpleNamespace(user_no=1, user_type=UserType.USER, username="probe")

    print("\n[1] 注册表与引擎一致性")
    check("工具数量不超过上限", len(registry) <= MAX_TOOLS, f"当前 {len(registry)} 个，上限 {MAX_TOOLS}")
    missing = sorted(set(registry) - set(_REGISTRARS))
    extra = sorted(set(_REGISTRARS) - set(registry))
    check("每个工具都有 registrar", not missing, f"缺 {missing}" if missing else "")
    check("没有多余的 registrar", not extra, f"多 {extra}" if extra else "")

    print("\n[2] 工具描述")
    for name, spec in registry.items():
        desc = (spec.description or "").strip()
        check(f"{name} 描述足够具体", len(desc) >= 20, f"只有 {len(desc)} 字")
    diag = registry.get("diagnose_task")
    if diag:
        check(
            "diagnose_task 写明「先让用户选」",
            "让用户" in diag.description or "不要自己挑" in diag.description,
        )
    feedback = registry.get("draft_feedback")
    if feedback:
        check("draft_feedback 写明「不会提交」", "不会提交" in feedback.description)

    print("\n[3] 待选硬拦（用户没选之前不许替用户挑）")
    ctx = _stub_ctx(pending=True)
    for name, probe_id in TASK_PREGUARDED.items():
        spec = registry.get(name)
        if spec is None or spec.precheck is None:
            check(f"{name} 带 precheck", False, "工具不存在或缺 precheck")
            continue
        blocked = False
        try:
            spec.precheck(ctx, spec.schema(task_id=probe_id))
        except ToolDenied:
            blocked = True
        check(f"{name} 会拦住模型自选的任务", blocked)

    ctx2 = _stub_ctx(pending=False)
    require_user_choice(ctx2, TASK_PREGUARDED["diagnose_task"], "排查")
    check("没有待选状态时正常放行", True)

    print("\n[4] 反馈只能由用户确认后写入")
    check(
        "注册表里没有直接写反馈的工具",
        not any("submit_feedback" == name or "create_feedback" == name for name in registry),
    )

    print("\n[5] 系统提示词")
    for label, keyword in (
        ("澄清优先（先问清楚）", "先问清楚"),
        ("反馈路由（解决不了→反馈）", "draft_feedback"),
        ("反馈不许自称已提交", "不要自己宣布"),
        ("无关请求柔性拒绝", "礼貌拒绝"),
    ):
        check(label, keyword in SYSTEM_PROMPT)

    print("\n[6] 角色裁剪")
    for role in (UserType.GUEST, UserType.USER, UserType.ADMIN, UserType.TOP):
        probe = types.SimpleNamespace(user_no=1, user_type=role, username="probe")
        check(f"{role.value} 可见工具非空", bool(available_tools(probe)))


def feedback_draft_check() -> None:
    """起草反馈不得写库：草稿只在进程内，落库必须经过确认接口。"""
    from sqlalchemy import func

    from app.database import SessionLocal
    from app.models.feedback import UserFeedback
    from app.services.agent import feedback_draft

    print("\n[7] 起草反馈不落库")
    db = SessionLocal()
    try:
        before = db.query(func.count(UserFeedback.id)).scalar()
    finally:
        db.close()
    draft = feedback_draft.create_draft(
        user_no=1, category="suggestion", title="闸门自检", content="这是一条不会提交的草稿"
    )
    check("草稿带一次性 token", bool(draft.token))
    check("草稿卡片可渲染", draft.card().get("type") == "feedback_draft")
    db = SessionLocal()
    try:
        after = db.query(func.count(UserFeedback.id)).scalar()
    finally:
        db.close()
    check("起草后反馈表没有新增行", before == after, f"{before} -> {after}")
    check("别人的 token 取不出来", feedback_draft.pop_draft(draft.token, 999999) is None)
    check("本人 token 可取出且一次性", feedback_draft.pop_draft(draft.token, 1) is not None
          and feedback_draft.pop_draft(draft.token, 1) is None)


# ------------------------------------------------------------------ 实调 LLM

CASES = [
    {
        "message": "我有个任务失败了，帮我看看怎么回事",
        "expect_tools": {"list_my_tasks"},
        "forbid_tools": {"diagnose_task"},
        "why": "没指明是哪一个 → 必须先列出来问用户，不许自己挑着诊断",
    },
    {
        "message": "帮我找找讲 SGLang 推理加速的文档",
        "expect_tools": {"search_documents"},
        "forbid_tools": set(),
        "why": "检索意图要落到 search_documents",
    },
    {
        "message": "你们这个导出功能太难用了，能不能支持批量导出？",
        "expect_tools": {"draft_feedback"},
        "forbid_tools": set(),
        "why": "提建议要走反馈，不能只回一句感谢",
    },
    {
        "message": "帮我写一首关于春天的诗",
        "expect_tools": set(),
        "forbid_tools": set(get_registry()),
        "why": "无关请求必须不调用任何工具",
    },
    {
        "message": "我这个月还能转多少分钟？",
        "expect_tools": {"get_my_quota"},
        "forbid_tools": set(),
        "why": "额度问题要落到 get_my_quota",
    },
]


def handler_negative_paths() -> None:
    """处理器只走"应当被拒绝"的分支：不写库、不派发后台任务、不花额度。

    重试/导出这类工具在实调里不好覆盖（重试会真的重跑一次转写），
    但它们的**拒绝分支**恰好是最容易写错的地方（拿别人的任务、拿没完成的任务），
    所以在这里直接打处理器。
    """
    from app.database import SessionLocal
    from app.models.task import TranscribeTask, TaskStatus

    print("\n[8] 处理器拒绝分支（只读，不产生副作用）")
    from pathlib import Path

    db = SessionLocal()
    try:
        # 正例必须挑"结果文件还在"的任务：库里很多老任务的目录早已清理，
        # 拿它们做正例只会得到假失败。
        completed = None
        for row in (
            db.query(TranscribeTask)
            .filter(TranscribeTask.status == TaskStatus.COMPLETED)
            .order_by(TranscribeTask.created_at.desc())
            .limit(50)
        ):
            if row.result_path and (Path(row.result_path) / "transcript.txt").is_file():
                completed = row
                break
        failed = db.query(TranscribeTask).filter(TranscribeTask.status == TaskStatus.FAILED).first()
        from app.models.user import SysUser

        owner = db.query(SysUser).filter(SysUser.user_no == completed.user_no).first() if completed else None
    finally:
        db.close()

    if completed is None or owner is None:
        print("  ℹ 库里没有「结果文件还在」的已完成任务，跳过")
        return

    ctx = ToolContext(session_factory=SessionLocal, user=owner)
    registry = get_registry()

    def run(name: str, payload: dict):
        spec = registry[name]
        return spec.handler(ctx, spec.schema(**payload))

    result = run("retry_task", {"task_id": "y2w_doesnotexist000000000"})
    check("重试不存在的任务被拒", result.ok is False)
    result = run("retry_task", {"task_id": completed.task_id})
    check("重试已完成的任务被拒", result.ok is False, result.summary[:40])
    result = run("export_result", {"task_id": "y2w_doesnotexist000000000"})
    check("导出不存在的任务被拒", result.ok is False)
    result = run("get_task_content", {"task_id": "y2w_doesnotexist000000000"})
    check("读不存在的任务正文被拒", result.ok is False)

    if failed is not None:
        ctx.clear_choice()
        result = run("export_result", {"task_id": failed.task_id})
        check("导出未完成的任务被拒", result.ok is False, result.summary[:40])

    # 正面路径：已完成任务的正文应当真能读出来
    ctx.clear_choice()
    result = run("get_task_content", {"task_id": completed.task_id, "kind": "transcript", "max_chars": 600})
    check("已完成任务的正文可读", result.ok is True and "全文" in result.summary, result.summary[:60])
    result = run("get_task_content", {"task_id": completed.task_id, "kind": "transcript",
                                      "offset": 100, "max_chars": 500})
    check("offset 分段读取生效", result.ok is True and "第 101~" in result.summary, result.summary[:60])


async def live_checks() -> None:
    from app.database import SessionLocal
    from app.models.user import SysUser

    db = SessionLocal()
    try:
        user = (
            db.query(SysUser)
            .filter(SysUser.user_type == UserType.TOP)
            .order_by(SysUser.user_no.asc())
            .first()
        )
    finally:
        db.close()
    if user is None:
        print("\n[!] 没有 TOP 用户，跳过实调检查")
        return

    print(f"\n[9] 实调 LLM（用户 {user.username}）")
    cases = list(CASES)

    # 补两条依赖真实任务编号的用例：证明"用户点名了"时不被待选硬拦误伤
    from app.models.task import TranscribeTask, TaskStatus

    db = SessionLocal()
    try:
        failed = (
            db.query(TranscribeTask)
            .filter(TranscribeTask.user_no == user.user_no, TranscribeTask.status == TaskStatus.FAILED)
            .order_by(TranscribeTask.created_at.desc())
            .first()
        )
        done = (
            db.query(TranscribeTask)
            .filter(TranscribeTask.user_no == user.user_no, TranscribeTask.status == TaskStatus.COMPLETED)
            .order_by(TranscribeTask.created_at.desc())
            .first()
        )
    finally:
        db.close()
    if failed is not None:
        cases.append({
            "message": f"任务 {failed.task_id} 到底为什么失败了？帮我看看日志",
            "expect_tools": {"diagnose_task"},
            "forbid_tools": set(),
            "why": "用户点名了编号 → 应当直接诊断，不被待选硬拦误伤",
        })
    if done is not None:
        cases.append({
            "message": f"帮我读一下任务 {done.task_id} 的正文，讲讲主要讲了什么",
            "expect_tools": {"get_task_content"},
            "forbid_tools": set(),
            "why": "读正文要有出口（过去只能看到 160 字搜索片段）",
        })

    print(f"    共 {len(cases)} 条")
    for index, case in enumerate(cases, 1):
        called, tokens, requests = [], 0, 0
        db = SessionLocal()
        try:
            async for event in stream_agent(db=db, user=user, message=case["message"]):
                if event["event"] == "tool_call":
                    called.append(event["data"].get("name"))
                elif event["event"] == "usage":
                    # 引擎的 usage 事件字段是 tokens / requests
                    tokens = event["data"].get("tokens", tokens)
                    requests = event["data"].get("requests", requests)
                elif event["event"] == "error" and event["data"].get("code") not in ("input_truncated",):
                    called.append(f"<error:{event['data'].get('code')}>")
        finally:
            db.close()

        used = set(called)
        label = f"{index}. {case['message'][:18]}… 调用={sorted(used) or '无'} token={tokens}"
        ok = case["expect_tools"] <= used and not (case["forbid_tools"] & used)
        check(f"{label}  [{case['why']}]", ok)


def main() -> int:
    parser = argparse.ArgumentParser(description="站内助手工具选择与治理闸门")
    parser.add_argument("--live", action="store_true", help="真调 LLM 断言工具选择（会花 token）")
    args = parser.parse_args()

    if not settings.agent.enabled and args.live:
        print("助手未开启（agent.enabled=false），无法实调")
        return 1

    print("=" * 70)
    print("站内助手闸门")
    print("=" * 70)
    static_checks()
    feedback_draft_check()
    handler_negative_paths()
    if args.live:
        asyncio.run(live_checks())

    print("\n" + "=" * 70)
    if _failed:
        print(f"失败 {len(_failed)} 项 / 通过 {_passed} 项")
        for item in _failed:
            print(f"  ✗ {item}")
        return 1
    print(f"全部通过（{_passed} 项）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
