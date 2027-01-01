"""认证 API 路由 — 登录、注册、验证码、退出、当前用户"""

import logging
import secrets
import threading
import time
from collections import OrderedDict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.logging_context import user_no_var
from app.models.user import SysUser, UserType
from app.services.auth_service import (
    create_guest_user, register_user, login_user,
    get_current_user, logout_user, login_by_phone,
)
from app.services.captcha_service import verify_captcha
from app.services.sms_service import send_sms_code, verify_sms_code
from app.config import settings, _get_server_port
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["认证"])

# Cookie 名称（带端口后缀，避免开发/生产环境共享同一 Cookie）
_server_port = _get_server_port()
TOKEN_COOKIE = f"y2w_token_{_server_port}"
TOKEN_MAX_AGE = 30 * 24 * 3600  # 30 天


class LoginRequest(BaseModel):
    username: str
    password: str
    captcha_verify_param: str = ""


class PhoneLoginRequest(BaseModel):
    phone: str
    sms_code: str
    captcha_verify_param: str = ""


class RegisterRequest(BaseModel):
    username: str
    display_name: str
    password: str
    phone: str = ""
    sms_code: str = ""
    captcha_verify_param: str = ""


class GuestLoginRequest(BaseModel):
    captcha_verify_param: str = ""


class GuestUpgradeRequest(BaseModel):
    display_name: str
    password: str


class ResetPasswordRequest(BaseModel):
    phone: str
    sms_code: str
    new_password: str
    captcha_verify_param: str = ""


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class ChangeDisplayNameRequest(BaseModel):
    display_name: str


def _get_client_ip(request: Request) -> str:
    """获取客户端 IP"""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def _set_token_cookie(response: Response, token: str):
    """设置 Token Cookie"""
    response.set_cookie(
        key=TOKEN_COOKIE,
        value=token,
        max_age=TOKEN_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )


async def get_current_user_dep(
    request: Request,
    db: Session = Depends(get_db),
) -> SysUser:
    """FastAPI 依赖注入：获取当前登录用户，未登录返回 401"""
    token = request.cookies.get(TOKEN_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    user = get_current_user(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="登录已过期")
    user_no_var.set(str(user.user_no))
    return user


def get_optional_user_dep(
    request: Request,
    db: Session = Depends(get_db),
) -> Optional[SysUser]:
    """FastAPI 依赖注入：获取当前登录用户（可选，未登录返回 None）"""
    token = request.cookies.get(TOKEN_COOKIE)
    if not token:
        return None
    return get_current_user(db, token)


# Both production sites run on this machine. Only a short-lived, one-use
# reference crosses the browser. Neither site needs a parent-domain cookie.
_HUB = "https://private.ai-y2w.com"
_HANDOFF_TTL = 30
_handoffs: OrderedDict[str, tuple[float, str, str]] = OrderedDict()
_handoff_lock = threading.Lock()


def _direct(request: Request) -> bool:
    return (
        request.client is not None and request.client.host in ("127.0.0.1", "::1")
        and request.headers.get("host") in (f"127.0.0.1:{_server_port}", f"localhost:{_server_port}")
        and not any(h in request.headers for h in (
            "forwarded", "x-real-ip", "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"
        ))
    )


@router.post("/createhubs", include_in_schema=False)
def createhubs_code(request: Request, response: Response, db: Session = Depends(get_db)):
    origin = request.headers.get("origin")
    local = _direct(request) and origin == f"http://{request.url.hostname}:5000"
    if _server_port != 3000 or (origin != _HUB and not local):
        raise HTTPException(403, "来源不受支持")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Vary"] = "Origin"
    token = request.cookies.get(TOKEN_COOKIE)
    user = get_current_user(db, token) if token else None
    if not user or (user.user_type == UserType.TOP and not local):
        return {"code": None}

    code = secrets.token_urlsafe(32)
    with _handoff_lock:
        now = time.monotonic()
        while _handoffs and (len(_handoffs) >= 1024 or next(iter(_handoffs.values()))[0] <= now):
            _handoffs.popitem(last=False)
        _handoffs[code] = (now + _HANDOFF_TTL, origin, token)
    return {"code": code}


class HubExchange(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    origin: str


@router.post("/createhubs/exchange", include_in_schema=False)
def exchange_createhubs(body: HubExchange, request: Request, response: Response, db: Session = Depends(get_db)):
    # Only the direct backend connection can receive the session cookie.
    if not _direct(request) or "origin" in request.headers or "sec-fetch-mode" in request.headers:
        raise HTTPException(403, "仅限本机服务")
    with _handoff_lock:
        entry = _handoffs.pop(body.code, None)
    if not entry or entry[0] <= time.monotonic() or entry[1] != body.origin:
        raise HTTPException(401, "登录码已失效")
    user = get_current_user(db, entry[2])
    if not user or (user.user_type == UserType.TOP and body.origin == _HUB):
        raise HTTPException(401, "登录已失效")
    response.headers["Cache-Control"] = "no-store"
    _set_token_cookie(response, entry[2])
    return {"user": user.to_dict()}


@router.get("/captcha", summary="获取验证码配置")
async def get_captcha():
    """返回阿里云验证码2.0的 SDK 初始化配置"""
    logger.info("获取验证码配置")
    cfg = settings.captcha
    if not cfg.app_key or not cfg.scene_id:
        logger.info("验证码未配置，返回 disabled")
        return {"disabled": True}
    return {
        "disabled": False,
        "app_key": cfg.app_key,
        "scene_id": cfg.scene_id,
    }


class SmsSendRequest(BaseModel):
    phone: str
    captcha_verify_param: str = ""
    purpose: str = ""  # reset_password / register / bind / upgrade


def _mask_phone(phone: str) -> str:
    """脱敏手机号: 138****1234"""
    if len(phone) >= 7:
        return phone[:3] + "****" + phone[-4:]
    return phone


@router.post("/sms/send", summary="发送短信验证码")
async def sms_send(request: Request, body: SmsSendRequest, db: Session = Depends(get_db)):
    """发送短信验证码（需先过人机验证，TOP用户免验证）"""
    logger.info(f"发送短信: {_mask_phone(body.phone)}, purpose={body.purpose}")
    # 通过手机号查询用户，TOP用户免人机验证
    phone_user = db.query(SysUser).filter(SysUser.phone == body.phone).first()
    if not phone_user or phone_user.user_type != UserType.TOP:
        # 非TOP用户需要人机验证
        if not verify_captcha(body.captcha_verify_param):
            raise HTTPException(status_code=400, detail="人机验证未通过")

    ip = _get_client_ip(request)

    # 忘记密码场景：检查手机号是否已在系统中注册
    if body.purpose == "reset_password":
        exists = db.query(SysUser).filter(
            SysUser.phone == body.phone, SysUser.phone_verified == True
        ).first()
        if not exists:
            raise HTTPException(status_code=404, detail="该手机号未注册")

    try:
        send_sms_code(db, body.phone, ip)
    except BusinessException as e:
        logger.warning(f"短信发送失败: {e.message}")
        raise HTTPException(status_code=e.status_code, detail=e.message)
    logger.info(f"短信已发送: {_mask_phone(body.phone)}")
    return {"message": "验证码已发送"}


@router.post("/guest", summary="游客访问（创建临时用户）")
async def guest_login(
    request: Request, response: Response,
    body: GuestLoginRequest = GuestLoginRequest(),
    db: Session = Depends(get_db),
):
    """创建临时用户并自动登录（需人机验证）"""
    logger.info("游客自动注册")
    if not verify_captcha(body.captcha_verify_param):
        logger.warning("游客注册: 人机验证未通过")
        raise HTTPException(status_code=400, detail="人机验证未通过")
    ip = _get_client_ip(request)
    user, token = create_guest_user(db, ip=ip)
    user_no_var.set(str(user.user_no))
    _set_token_cookie(response, token)
    logger.info(f"游客登录成功, user_no={user.user_no}, username={user.username}")
    return {"message": "游客登录成功", "user": user.to_dict()}


@router.post("/login", summary="用户登录")
async def login(request: Request, response: Response, body: LoginRequest, db: Session = Depends(get_db)):
    """账号密码登录"""
    logger.info(f"用户登录: {body.username}")
    # 先查询用户，TOP用户免人机验证
    target_user = db.query(SysUser).filter(SysUser.username == body.username).first()
    if not target_user or target_user.user_type != UserType.TOP:
        # 非TOP用户需要人机验证
        if not verify_captcha(body.captcha_verify_param):
            logger.warning(f"登录失败: 人机验证未通过, username={body.username}")
            raise HTTPException(status_code=400, detail="人机验证未通过")

    ip = _get_client_ip(request)
    try:
        user, token = login_user(db, body.username, body.password, ip=ip)
    except BusinessException as e:
        logger.warning(f"登录失败: {e.message}, username={body.username}")
        raise HTTPException(status_code=e.status_code, detail=e.message)

    user_no_var.set(str(user.user_no))
    _set_token_cookie(response, token)
    logger.info(f"登录成功, user_no={user.user_no}, username={user.username}")
    return {"message": "登录成功", "user": user.to_dict()}


@router.post("/login/phone", summary="手机号验证码登录")
async def phone_login(
    request: Request, response: Response,
    body: PhoneLoginRequest, db: Session = Depends(get_db),
):
    """通过手机号+短信验证码登录"""
    logger.info(f"手机号登录: {_mask_phone(body.phone)}")
    if not verify_captcha(body.captcha_verify_param):
        logger.warning(f"手机号登录: 人机验证未通过, phone={_mask_phone(body.phone)}")
        raise HTTPException(status_code=400, detail="人机验证未通过")
    if not settings.sms.enabled:
        raise HTTPException(status_code=400, detail="短信服务未启用")
    if not verify_sms_code(db, body.phone, body.sms_code):
        logger.warning(f"手机号登录: 验证码错误, phone={_mask_phone(body.phone)}")
        raise HTTPException(status_code=400, detail="短信验证码错误或已过期")

    ip = _get_client_ip(request)
    try:
        user, token = login_by_phone(db, body.phone, ip=ip)
    except BusinessException as e:
        logger.warning(f"手机号登录失败: {e.message}")
        raise HTTPException(status_code=e.status_code, detail=e.message)

    user_no_var.set(str(user.user_no))
    _set_token_cookie(response, token)
    logger.info(f"手机号登录成功, user_no={user.user_no}")
    return {"message": "登录成功", "user": user.to_dict()}


@router.post("/register", summary="用户注册")
async def register(request: Request, response: Response, body: RegisterRequest, db: Session = Depends(get_db)):
    """注册正式用户"""
    logger.info(f"用户注册: {body.username}")
    if not verify_captcha(body.captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")

    # 手机号验证（短信服务未启用时跳过）
    if settings.sms.enabled:
        if not body.phone or not body.sms_code:
            raise HTTPException(status_code=400, detail="请绑定手机号")
        if not verify_sms_code(db, body.phone, body.sms_code):
            raise HTTPException(status_code=400, detail="短信验证码错误或已过期")
        # 检查手机号是否已被绑定
        existing = db.query(SysUser).filter(SysUser.phone == body.phone).first()
        if existing:
            raise HTTPException(status_code=400, detail="该手机号已被其他账号绑定")

    # 校验账号格式
    if not body.username or len(body.username) < 3 or len(body.username) > 20:
        raise HTTPException(status_code=400, detail="账号长度需为3-20位")
    if not body.username.replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="账号仅支持字母、数字和下划线")
    if not body.password or len(body.password) < 6 or len(body.password) > 20:
        raise HTTPException(status_code=400, detail="密码长度需为6-20位")

    ip = _get_client_ip(request)
    try:
        user, token = register_user(db, body.username, body.display_name, body.password, ip=ip)
        # 如果提供了手机号且短信已验证通过，记录手机号
        if body.phone and body.sms_code:
            user.phone = body.phone
            user.phone_verified = True
            db.commit()
            db.refresh(user)
    except BusinessException as e:
        logger.warning(f"注册失败: {e.message}, username={body.username}")
        raise HTTPException(status_code=e.status_code, detail=e.message)

    user_no_var.set(str(user.user_no))
    _set_token_cookie(response, token)
    logger.info(f"注册成功, user_no={user.user_no}, username={user.username}")
    return {"message": "注册成功", "user": user.to_dict()}


@router.post("/reset-password", summary="忘记密码 - 通过手机号重置")
async def reset_password(request: Request, body: ResetPasswordRequest, db: Session = Depends(get_db)):
    """通过已认证的手机号重置密码"""
    logger.info(f"重置密码: {_mask_phone(body.phone)}")
    if not verify_captcha(body.captcha_verify_param):
        raise HTTPException(status_code=400, detail="人机验证未通过")
    if not body.phone or not body.sms_code or not body.new_password:
        raise HTTPException(status_code=400, detail="请填写完整信息")
    if len(body.new_password) < 6 or len(body.new_password) > 20:
        raise HTTPException(status_code=400, detail="密码长度需为6-20位")

    if not settings.sms.enabled:
        raise HTTPException(status_code=400, detail="短信服务未启用")

    if not verify_sms_code(db, body.phone, body.sms_code):
        raise HTTPException(status_code=400, detail="短信验证码错误或已过期")

    # 查找该手机号绑定的用户
    from app.services.auth_utils import hash_password
    target = db.query(SysUser).filter(SysUser.phone == body.phone, SysUser.phone_verified == True).first()
    if not target:
        raise HTTPException(status_code=404, detail="该手机号未绑定任何账号")
    if target.user_type == UserType.TOP:
        raise HTTPException(status_code=400, detail="TOP 用户无法通过此方式重置密码")

    target.password_hash = hash_password(body.new_password)
    db.commit()
    logger.info(f"密码重置成功, user_no={target.user_no}")
    return {"message": "密码重置成功，请返回登录"}


@router.post("/logout", summary="退出登录")
async def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """退出登录，清除 Cookie"""
    logger.info("退出登录")
    token = request.cookies.get(TOKEN_COOKIE)
    if token:
        logout_user(db, token)
    response.delete_cookie(key=TOKEN_COOKIE)
    logger.info("退出成功")
    return {"message": "已退出登录"}


@router.get("/me", summary="获取当前用户信息")
async def get_me(user: SysUser = Depends(get_current_user_dep), db: Session = Depends(get_db)):
    """获取当前登录用户信息（含配额）"""
    logger.info("获取当前用户信息")
    from app.services.quota_service import get_quota_info
    result = user.to_dict()
    result["quota"] = get_quota_info(db, user.user_no)
    # 是否需要绑定手机号提示
    result["need_bind_phone"] = (
        user.user_type != UserType.TOP
        and not (user.phone and user.phone_verified)
    )
    return result
