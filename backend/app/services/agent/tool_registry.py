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

    @property
    def is_staff(self) -> bool:
        return self.user.user_type in STAFF_ROLES

    def session(self):
        """每次工具调用开一个短会话（用完即关）。"""
        return self.session_factory()

    def push_card(self, card: dict) -> None:
        self.cards.append(card)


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
