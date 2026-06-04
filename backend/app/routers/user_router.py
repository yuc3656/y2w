"""用户管理 API 路由 — 个人主页、用户管理、修改密码、修改显示名"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import SysUser, UserType, UserStatus
from app.routers.auth_router import get_current_user_dep
from app.services.auth_service import (
    upgrade_guest_to_user, update_display_name, update_password,
    invalidate_user_sessions,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/user", tags=["用户管理"])


class UpgradeRequest(BaseModel):
    username: str
    display_name: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class ChangeDisplayNameRequest(BaseModel):
    display_name: str


class SetUserTypeRequest(BaseModel):
    user_no: int
    user_type: str  # user / admin


class SetUserStatusRequest(BaseModel):
    user_no: int
    status: str  # active / disabled


# ========== 个人主页 ==========

@router.put("/upgrade", summary="临时用户转正式用户")
async def upgrade_guest(
    body: UpgradeRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """临时用户转为正式用户"""
    if user.user_type != UserType.GUEST:
        raise HTTPException(status_code=400, detail="仅临时用户可转为正式用户")
    if not body.username or len(body.username) < 3 or len(body.username) > 20:
        raise HTTPException(status_code=400, detail="账号长度需为3-20位")
    if not body.username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="账号仅支持字母、数字和下划线")
    if not body.display_name or len(body.display_name.strip()) == 0:
        raise HTTPException(status_code=400, detail="请填写用户姓名")
    if not body.password or len(body.password) < 6 or len(body.password) > 20:
        raise HTTPException(status_code=400, detail="密码长度需为6-20位")

    try:
        updated = upgrade_guest_to_user(db, user, body.username.strip(), body.display_name.strip(), body.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"message": "转正成功", "user": updated.to_dict()}


@router.put("/display-name", summary="修改显示名")
async def change_display_name(
    body: ChangeDisplayNameRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """修改当前用户的显示名"""
    if not body.display_name or len(body.display_name.strip()) == 0:
        raise HTTPException(status_code=400, detail="显示名不能为空")
    updated = update_display_name(db, user, body.display_name.strip())
    return {"message": "修改成功", "user": updated.to_dict()}


@router.put("/password", summary="修改密码")
async def change_password(
    body: ChangePasswordRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """修改当前用户密码"""
    if not body.new_password or len(body.new_password) < 6 or len(body.new_password) > 20:
        raise HTTPException(status_code=400, detail="新密码长度需为6-20位")
    try:
        updated = update_password(db, user, body.old_password, body.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"message": "密码修改成功"}


# ========== 管理员 / TOP 用户管理 ==========

@router.get("/list", summary="获取用户列表（管理员/TOP）")
async def list_users(
    page: int = 1,
    page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取用户列表，仅管理员和 TOP 可访问"""
    if user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权限")

    query = db.query(SysUser).order_by(SysUser.user_no.asc())
    total = query.count()
    users = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [u.to_dict() for u in users],
    }


@router.put("/type", summary="设置用户类型（仅 TOP）")
async def set_user_type(
    body: SetUserTypeRequest,
    current_user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """指定/取消管理员身份，仅 TOP 可操作"""
    if current_user.user_type != UserType.TOP:
        raise HTTPException(status_code=403, detail="仅 TOP 用户可操作")

    target = db.query(SysUser).filter(SysUser.user_no == body.user_no).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")

    # 不能修改 TOP 用户类型
    if target.user_type == UserType.TOP:
        raise HTTPException(status_code=400, detail="不能修改 TOP 用户类型")

    try:
        target.user_type = UserType(body.user_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"无效的用户类型: {body.user_type}")

    db.commit()
    db.refresh(target)
    return {"message": "用户类型已更新", "user": target.to_dict()}


@router.put("/status", summary="设置用户状态（管理员/TOP）")
async def set_user_status(
    body: SetUserStatusRequest,
    current_user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """禁用/启用用户"""
    if current_user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权限")

    target = db.query(SysUser).filter(SysUser.user_no == body.user_no).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")

    # 不能禁用 TOP 用户
    if target.user_type == UserType.TOP:
        raise HTTPException(status_code=400, detail="不能禁用 TOP 用户")

    # 管理员不能禁用其他管理员，只有 TOP 可以
    if target.user_type == UserType.ADMIN and current_user.user_type != UserType.TOP:
        raise HTTPException(status_code=403, detail="管理员不能禁用其他管理员")

    try:
        target.status = UserStatus(body.status)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"无效的状态: {body.status}")

    db.commit()

    # 如果是禁用，立即失效所有会话
    if target.status == UserStatus.DISABLED:
        invalidate_user_sessions(db, target.user_no)

    db.refresh(target)
    return {"message": "用户状态已更新", "user": target.to_dict()}
