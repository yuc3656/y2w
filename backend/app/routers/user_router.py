"""用户管理 API 路由 — 个人主页、用户管理、修改密码、修改显示名"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import SysUser, UserType, UserStatus
from app.routers.auth_router import get_current_user_dep
from app.exceptions import BusinessException
from app.services.auth_service import (
    upgrade_guest_to_user, update_display_name, update_password,
    invalidate_user_sessions,
)
from app.services.sms_service import verify_sms_code
from app.services.quota_service import get_quota_info

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/user", tags=["用户管理"])


class UpgradeRequest(BaseModel):
    username: str
    display_name: str
    password: str
    phone: str = ""
    sms_code: str = ""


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


class PhoneBindRequest(BaseModel):
    phone: str
    sms_code: str = ""


class SetQuotaRequest(BaseModel):
    user_no: int
    monthly_limit_seconds: int  # 月度总额度（秒）
    used_seconds: int  # 当月已用额度（秒）


# ========== 个人主页 ==========

@router.put("/upgrade", summary="游客转正")
async def upgrade_guest(
    body: UpgradeRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """游客升级为正式用户（需绑定手机号）"""
    logger.info(f"游客转正: user_no={user.user_no}")
    if user.user_type != UserType.GUEST:
        raise HTTPException(status_code=400, detail="仅游客可升级为正式用户")
    if not body.username or len(body.username) < 3 or len(body.username) > 20:
        raise HTTPException(status_code=400, detail="账号长度需为3-20位")
    if not body.username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="账号仅支持字母、数字和下划线")
    if not body.display_name or len(body.display_name.strip()) == 0:
        raise HTTPException(status_code=400, detail="请填写用户姓名")
    if not body.password or len(body.password) < 6 or len(body.password) > 20:
        raise HTTPException(status_code=400, detail="密码长度需为6-20位")

    # 手机号验证（短信服务未启用时跳过）
    if settings.sms.enabled:
        if not body.phone or not body.sms_code:
            raise HTTPException(status_code=400, detail="请绑定手机号")
        if not verify_sms_code(db, body.phone, body.sms_code):
            raise HTTPException(status_code=400, detail="短信验证码错误或已过期")
        existing_phone = db.query(SysUser).filter(
            SysUser.phone == body.phone, SysUser.user_no != user.user_no
        ).first()
        if existing_phone:
            raise HTTPException(status_code=400, detail="该手机号已被其他账号绑定")

    try:
        updated = upgrade_guest_to_user(db, user, body.username.strip(), body.display_name.strip(), body.password)
        # 绑定手机号
        if body.phone and body.sms_code:
            updated.phone = body.phone
            updated.phone_verified = True
            db.commit()
            db.refresh(updated)
    except BusinessException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return {"message": "转正成功", "user": updated.to_dict()}


@router.put("/display-name", summary="修改显示名")
async def change_display_name(
    body: ChangeDisplayNameRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """修改当前用户的显示名"""
    logger.info(f"修改昵称: user_no={user.user_no}")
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
    logger.info(f"修改密码: user_no={user.user_no}")
    if not body.new_password or len(body.new_password) < 6 or len(body.new_password) > 20:
        raise HTTPException(status_code=400, detail="新密码长度需为6-20位")
    try:
        updated = update_password(db, user, body.old_password, body.new_password)
    except BusinessException as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    return {"message": "密码修改成功"}


@router.post("/phone/bind", summary="绑定手机号")
async def bind_phone(
    body: PhoneBindRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """已登录用户绑定手机号"""
    logger.info(f"绑定手机: user_no={user.user_no}")
    if not body.phone or not body.phone.isdigit() or len(body.phone) != 11:
        raise HTTPException(status_code=400, detail="请输入正确的手机号")

    if settings.sms.enabled:
        if not body.sms_code:
            raise HTTPException(status_code=400, detail="请输入短信验证码")
        if not verify_sms_code(db, body.phone, body.sms_code):
            raise HTTPException(status_code=400, detail="短信验证码错误或已过期")

    # 检查手机号是否已被他人绑定
    existing = db.query(SysUser).filter(
        SysUser.phone == body.phone, SysUser.user_no != user.user_no
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="该手机号已被其他账号绑定")

    user.phone = body.phone
    user.phone_verified = True
    db.commit()
    db.refresh(user)
    logger.info(f"User {user.user_no} bound phone")
    return {"message": "手机号绑定成功", "user": user.to_dict()}


@router.get("/quota", summary="获取当前用户配额信息")
async def get_my_quota(
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取当前用户的月度配额信息"""
    logger.info(f"获取配额: user_no={user.user_no}")
    return get_quota_info(db, user.user_no)


class SetDefaultAsrModelRequest(BaseModel):
    asr_model: str


@router.put("/default-asr-model", summary="设置默认ASR模型")
async def set_default_asr_model(
    body: SetDefaultAsrModelRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """设置用户的默认ASR模型偏好"""
    logger.info(f"设置默认ASR: user_no={user.user_no}, model={body.asr_model}")
    user.default_asr_model = body.asr_model
    db.commit()
    return {"message": "默认模型已更新", "default_asr_model": body.asr_model}


# ========== 用户通用配置 ==========

class SetConfigRequest(BaseModel):
    value: str


@router.get("/config", summary="获取当前用户所有配置")
async def get_user_config(
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取当前用户的所有配置项，返回 {key: value} 字典"""
    from app.models.user_config import UserConfig
    configs = db.query(UserConfig).filter(UserConfig.user_no == user.user_no).all()
    return {c.config_key: c.config_value for c in configs}


@router.put("/config/{key}", summary="设置用户配置项")
async def set_user_config(
    key: str,
    body: SetConfigRequest,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """设置或更新用户的某个配置项"""
    from app.models.user_config import UserConfig
    config = db.query(UserConfig).filter(
        UserConfig.user_no == user.user_no,
        UserConfig.config_key == key,
    ).first()
    if config:
        config.config_value = body.value
    else:
        config = UserConfig(user_no=user.user_no, config_key=key, config_value=body.value)
        db.add(config)
    db.commit()
    return {"key": key, "value": body.value}


# ========== 管理员 / TOP 用户管理 ==========

@router.get("/list", summary="获取用户列表（管理员/TOP）")
async def list_users(
    page: int = 1,
    page_size: int = 20,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取用户列表，仅管理员和 TOP 可访问。排序: TOP→管理员→正式→游客，组内按编号升序。"""
    logger.info(f"获取用户列表: page={page}")
    if user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权限")

    from sqlalchemy import case
    from app.models.quota import UserQuota

    type_order = case(
        (SysUser.user_type == UserType.TOP, 0),
        (SysUser.user_type == UserType.ADMIN, 1),
        (SysUser.user_type == UserType.USER, 2),
        else_=3,
    )

    query = db.query(SysUser).order_by(type_order, SysUser.user_no.asc())
    total = query.count()
    users = query.offset((page - 1) * page_size).limit(page_size).all()

    # 批量查询配额信息
    user_nos = [u.user_no for u in users]
    quotas = {}
    if user_nos:
        quota_records = db.query(UserQuota).filter(UserQuota.user_no.in_(user_nos)).all()
        quotas = {q.user_no: q for q in quota_records}

    items = []
    for u in users:
        item = u.to_dict(mask_phone=False)
        q = quotas.get(u.user_no)
        if q:
            item["monthly_limit_seconds"] = q.monthly_limit_seconds
            item["used_seconds"] = q.used_seconds
            item["quota_unlimited"] = q.unlimited
        else:
            item["monthly_limit_seconds"] = None
            item["used_seconds"] = None
            item["quota_unlimited"] = False
        items.append(item)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


@router.put("/type", summary="设置用户类型（仅 TOP）")
async def set_user_type(
    body: SetUserTypeRequest,
    current_user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """指定/取消管理员身份，仅 TOP 可操作"""
    logger.info(f"设置用户类型: target_user_no={body.user_no}, user_type={body.user_type}")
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
    logger.info(f"设置用户状态: target_user_no={body.user_no}, status={body.status}")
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


@router.put("/quota/reset", summary="编辑用户月度配额（管理员/TOP）")
async def reset_user_quota(
    body: SetQuotaRequest,
    current_user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """编辑用户月度配额，管理员和 TOP 可操作"""
    logger.info(f"编辑用户配额: target_user_no={body.user_no}, limit={body.monthly_limit_seconds}s, used={body.used_seconds}s")
    if current_user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权限")

    from app.models.quota import UserQuota
    from app.services.quota_service import reserved_seconds
    quota = db.query(UserQuota).filter(UserQuota.user_no == body.user_no).with_for_update().first()
    if not quota:
        raise HTTPException(status_code=404, detail="该用户暂无配额记录")
    if body.monthly_limit_seconds < 0:
        raise HTTPException(status_code=400, detail="总额度不能为负数")
    if body.used_seconds < 0:
        raise HTTPException(status_code=400, detail="已使用额度不能为负数")
    reserved = reserved_seconds(db, quota, lock=True)
    if reserved and body.used_seconds + reserved > body.monthly_limit_seconds:
        raise HTTPException(status_code=409, detail=f"进行中的任务已预占 {reserved} 秒，请保留足够额度")
    quota.monthly_limit_seconds = body.monthly_limit_seconds
    quota.used_seconds = body.used_seconds
    quota.limit_manually_set = True
    db.commit()
    return {"message": "配额已更新"}
