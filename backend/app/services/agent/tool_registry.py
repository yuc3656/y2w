"""工具注册表与权限门。

设计要点（对应设计文档 3.2）：

- **权限门是硬编码的 `precheck`，不写在提示词里。** 模型即使被诱导要求越权，
  也只会拿到 `ToolResult(ok=False, summary="无权访问")`，拿不到数据。
- 工具结果分两半：`summary` 给模型（受字符上限约束，省 token），
  `card` 给前端渲染（不占 token）。
- 每个工具声明允许的角色，未授权的工具根本不会出现在模型的工具列表里。
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Type

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models.user import SysUser, UserType


ALL_ROLES = (UserType.GUEST, UserType.USER, UserType.ADMIN, UserType.TOP)
SIGNED_IN_ROLES = (UserType.GUEST, UserType.USER, UserType.ADMIN, UserType.TOP)
STAFF_ROLES = (UserType.ADMIN, UserType.TOP)


class ToolDenied(RuntimeError):
    """权限门拒绝：只把拒绝原因回喂模型，不暴露任何数据。"""


class ToolArgumentError(RuntimeError):
    """参数不合法（让模型自己改正）。"""


def require_user_choice(ctx: "ToolContext", target_id: str, action: str = "处理") -> None:
    """把「别替用户挑，先让他选」做成硬约束，而不是提示词里的一句请求。

    场景：用户只说"我的任务失败了"，`list_my_tasks` 把 5 条失败任务摆成卡片，
    模型拿到编号后会**替用户决策**——挨个诊断再一次性总结。既烧 token 又给用户
    一堆读不完的东西（这是真实反馈里最突出的问题）。

    做法：`list_my_tasks` 摆出多条候选时调用 `ctx.offer_choice()` 登记，
    针对其中某一条的动作（诊断 / 重试 / 删除）在 precheck 里先过这一关：
    候选仍在待选状态 → `ToolDenied`，模型只能把选择权交回用户。

    作用域是**单次运行**（= 单条用户消息），所以用户在下一轮点名任务时
    不会残留任何限制；只有"同一轮里刚列完就自己挑"会被挡。
    """
    pending = ctx.pending_choice
    tid = (target_id or "").strip()
    if not pending or len(tid) < 6:
        return
    for cid in pending.get("ids") or ():
        if cid == tid or cid.startswith(tid) or tid.startswith(cid):
            raise ToolDenied(
                f"用户还没有选定要{action}的{pending.get('label', '条目')}。"
                f"请把选择交给用户：说明你已经在卡片里列出候选项，让他点选（或直接问他是哪一个），"
                f"不要自己替他挑一个{action}。"
            )


@dataclass
class ToolContext:
    """一次运行内的工具上下文：谁在问、怎么拿 DB 会话、当前页面是什么。

    **不要在这里放一个共享的 Session。** pydantic-ai 会把同步工具丢到线程池里跑，
    模型也可能并行发起多个工具调用；同一个 Session 被多线程共用会让 pymysql 连接
    直接损坏（实测报 `read of closed file` / `Packet sequence number wrong`）。
    所以这里只放会话工厂，每个工具用自己的会话。
    """
    session_factory: Callable[[], Session]
    user: SysUser
    page: Optional[str] = None
    task_id: Optional[str] = None
    loop: Any = None                                # 事件循环，用于派发后台任务
    cards: list = field(default_factory=list)      # 由引擎收集，最后发给前端
    # 已经摆到用户面前、但用户还没选的候选（由 list_my_tasks 之类的东西填）。
    # 作用见 require_user_choice()：把「别自己挑，先让用户选」从提示词约束变成硬约束。
    pending_choice: Optional[dict] = None

    @property
    def is_staff(self) -> bool:
        return self.user.user_type in STAFF_ROLES

    def session(self):
        """每次工具调用开一个短会话（用完即关）。"""
        return self.session_factory()

    def push_card(self, card: dict) -> None:
        self.cards.append(card)

    def offer_choice(self, kind: str, ids: list[str], label: str) -> None:
        """登记一批候选：用户还没在卡片里选，后续针对其中单项的动作要被挡住。"""
        self.pending_choice = {"kind": kind, "ids": list(ids), "label": label}

    def clear_choice(self) -> None:
        self.pending_choice = None


@dataclass
class ToolResult:
    summary: str                                    # 给模型
    card: Optional[dict] = None                     # 给前端
    ok: bool = True


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: Type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], ToolResult]
    precheck: Optional[Callable[[ToolContext, BaseModel], None]] = None
    roles: tuple = ALL_ROLES
    # 需要前端渲染上传卡片等交互时打开；结果仍会走 card 事件
    interactive: bool = False

    def allowed_for(self, user: SysUser) -> bool:
        return user.user_type in self.roles

    def run(self, ctx: ToolContext, args: BaseModel) -> ToolResult:
        if self.precheck is not None:
            self.precheck(ctx, args)          # 抛 ToolDenied 即拒绝
        return self.handler(ctx, args)


_REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> ToolSpec:
    _REGISTRY[spec.name] = spec
    return spec


def get_registry() -> dict[str, ToolSpec]:
    return dict(_REGISTRY)


def available_tools(user: SysUser) -> list[ToolSpec]:
    return [spec for spec in _REGISTRY.values() if spec.allowed_for(user)]
