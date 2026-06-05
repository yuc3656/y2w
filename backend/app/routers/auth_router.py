"""认证 API 路由 — 登录、注册、验证码、退出、当前用户"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import SysUser, UserType
from app.services.auth_service import (
    create_guest_user, register_user, login_user,
    get_current_user, logout_user,
)
from app.services.captcha_service import generate_captcha, verify_captcha
from app.config import _get_server_port

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["认证"])

# Cookie 名称（带端口后缀，避免开发/生产环境共享同一 Cookie）
_server_port = _get_server_port()
TOKEN_COOKIE = f"y2w_token_{_server_port}"
TOKEN_MAX_AGE = 30 * 24 * 3600  # 30 天


class LoginRequest(BaseModel):
    username: str
    password: str
    captcha_id: str
    captcha_answer: str


class RegisterRequest(BaseModel):
    username: str
    display_name: str
    password: str
    captcha_id: str
    captcha_answer: str


class GuestUpgradeRequest(BaseModel):
    display_name: str
    password: str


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


def get_current_user_dep(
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


@router.get("/captcha", summary="获取图形验证码")
async def get_captcha():
    """生成算术验证码"""
    captcha_id, question, _ = generate_captcha()
    return {"captcha_id": captcha_id, "question": question}


@router.post("/guest", summary="游客访问（创建临时用户）")
async def guest_login(request: Request, response: Response, db: Session = Depends(get_db)):
    """创建临时用户并自动登录"""
    ip = _get_client_ip(request)
    user, token = create_guest_user(db, ip=ip)
    _set_token_cookie(response, token)
    return {"message": "游客登录成功", "user": user.to_dict()}


@router.post("/login", summary="用户登录")
async def login(request: Request, response: Response, body: LoginRequest, db: Session = Depends(get_db)):
    """账号密码登录"""
    # 验证验证码
    if not verify_captcha(body.captcha_id, body.captcha_answer):
        raise HTTPException(status_code=400, detail="验证码错误或已过期")

    ip = _get_client_ip(request)
    try:
        user, token = login_user(db, body.username, body.password, ip=ip)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))

    _set_token_cookie(response, token)
    return {"message": "登录成功", "user": user.to_dict()}


@router.post("/register", summary="用户注册")
async def register(request: Request, response: Response, body: RegisterRequest, db: Session = Depends(get_db)):
    """注册正式用户"""
    # 验证验证码
    if not verify_captcha(body.captcha_id, body.captcha_answer):
        raise HTTPException(status_code=400, detail="验证码错误或已过期")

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
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    _set_token_cookie(response, token)
    return {"message": "注册成功", "user": user.to_dict()}


@router.post("/logout", summary="退出登录")
async def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """退出登录，清除 Cookie"""
    token = request.cookies.get(TOKEN_COOKIE)
    if token:
        logout_user(db, token)
    response.delete_cookie(key=TOKEN_COOKIE)
    return {"message": "已退出登录"}


@router.get("/me", summary="获取当前用户信息")
async def get_me(user: SysUser = Depends(get_current_user_dep)):
    """获取当前登录用户信息"""
    return user.to_dict()
