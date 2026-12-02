"""认证服务 — 登录、注册、会话管理、游客创建"""

import logging
import secrets
import string
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import SysUser, SysUserSession, UserType, UserStatus
from app.services.auth_utils import hash_password, verify_password
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

# 同一用户最大会话数
MAX_SESSIONS = 8


def _generate_guest_username() -> str:
    """生成临时用户 username: guest_ + 6 位随机串。

    这里**必须用 secrets 而不是 random**：`random` 是进程级全局状态，
    而 SenseVoice/funasr 在启动预加载（`preload_model()`）时会 `random.seed(固定值)`，
    之后整个进程的 `random` 都跑同一条固定序列；每次重启都从头重放。

    实测（2026-12 排查）：生产日志里 4 个多月累计 222 次
    `Duplicate entry 'guest_xxx'`，只涉及 13 个名字，且这 13 个名字是
    **同一串字符的不同偏移切片**（1wj693 / wj6936 / j6936l / 6936l0 …）——
    因为每次重启时前面被 consume 的随机数个数会有几个字符的漂移。
    结果是「新进程的前几次游客登录必然撞库 → 整批 500」，
    表现为游客登录时好时坏、连点几次才成功。

    `secrets.choice` 走 SystemRandom（`os.urandom`），不吃任何 seed。
    """
    alphabet = string.ascii_lowercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"guest_{suffix}"


def _generate_guest_display_name(user_no: int) -> str:
    """生成临时用户 display_name: 游客+编号"""
    return f"游客{user_no}"


def _get_next_user_no(db: Session) -> int:
    """获取下一个可用的 user_no（从 10001 递增，永不回收）"""
    max_no = db.query(SysUser.user_no).order_by(SysUser.user_no.desc()).first()
    if max_no and max_no[0]:
        return max_no[0] + 1
    return 10001


def create_guest_user(db: Session, ip: Optional[str] = None) -> tuple[SysUser, str]:
    """
    创建临时用户并建立会话

    Returns:
        (user, token)
    """
    max_attempts = 5
    last_error: Optional[Exception] = None

    for attempt in range(max_attempts):
        user_no = _get_next_user_no(db)
        username = _generate_guest_username()
        display_name = _generate_guest_display_name(user_no)

        # 先查再插：用户名/编号冲突时给出可读日志，也少一次回滚
        if db.query(SysUser.id).filter(SysUser.username == username).first():
            last_error = None
            logger.warning("游客用户名已存在，重试 (%s/%s): %s", attempt + 1, max_attempts, username)
            continue

        user = SysUser(
            user_no=user_no,
            username=username,
            display_name=display_name,
            password_hash=None,
            user_type=UserType.GUEST,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            # 并发场景下 user_no 也可能撞（max+1 不是原子操作），一并重试
            db.rollback()
            last_error = exc
            logger.warning(
                "游客创建冲突 (%s/%s) username=%s user_no=%s: %s",
                attempt + 1, max_attempts, username, user_no, str(exc.orig)[:200],
            )
            continue

        token = _create_session(db, user.user_no, ip)
        db.commit()
        db.refresh(user)
        logger.info(f"Guest user created: user_no={user.user_no}, username={username}")
        return user, token

    logger.error("游客创建连续失败 %s 次，最后一次错误: %s", max_attempts, last_error)
    raise BusinessException("游客创建失败，请稍后再试", 503)


def register_user(
    db: Session, username: str, display_name: str, password: str, ip: Optional[str] = None
) -> tuple[SysUser, str]:
    """
    注册正式用户

    Returns:
        (user, token)
    """
    # 检查用户名是否已存在
    existing = db.query(SysUser).filter(SysUser.username == username).first()
    if existing:
        raise BusinessException(f"账号 '{username}' 已存在")

    user_no = _get_next_user_no(db)
    password_hash = hash_password(password)

    user = SysUser(
        user_no=user_no,
        username=username,
        display_name=display_name,
        password_hash=password_hash,
        user_type=UserType.USER,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.flush()

    token = _create_session(db, user.user_no, ip)
    db.commit()
    db.refresh(user)
    logger.info(f"User registered: user_no={user.user_no}, username={username}")
    return user, token


def login_user(
    db: Session, username: str, password: str, ip: Optional[str] = None
) -> tuple[SysUser, str]:
    """
    用户登录

    Returns:
        (user, token)

    Raises:
        ValueError: 账号或密码错误 / 用户被禁用
    """
    user = db.query(SysUser).filter(SysUser.username == username).first()
    if not user or not verify_password(password, user.password_hash or ""):
        raise BusinessException("账号或密码错误", 401)

    if user.status == UserStatus.DISABLED:
        raise BusinessException("账号已被禁用", 403)

    # TOP 用户仅允许 localhost 登录
    if user.user_type == UserType.TOP:
        if ip and ip not in ("127.0.0.1", "::1", "localhost"):
            raise BusinessException("TOP 用户仅允许本地登录", 403)

    # TOP 用户单点登录：先踢掉旧会话
    if user.user_type == UserType.TOP:
        db.query(SysUserSession).filter(SysUserSession.user_no == user.user_no).delete()

    token = _create_session(db, user.user_no, ip)

    # 更新最后登录时间
    user.last_login_at = datetime.now()
    db.commit()
    db.refresh(user)
    logger.info(f"User logged in: user_no={user.user_no}, username={username}")
    return user, token


def get_current_user(db: Session, token: str) -> Optional[SysUser]:
    """
    根据 Token 获取当前用户，同时续期会话

    Returns:
        用户对象，如果 Token 无效或用户被禁用则返回 None
    """
    session = db.query(SysUserSession).filter(SysUserSession.token == token).first()
    if not session:
        return None

    user = db.query(SysUser).filter(SysUser.user_no == session.user_no).first()
    if not user or user.status == UserStatus.DISABLED:
        return None

    # 续期会话
    session.last_active_at = datetime.now()
    db.commit()

    return user


def logout_user(db: Session, token: str):
    """退出登录，删除会话"""
    db.query(SysUserSession).filter(SysUserSession.token == token).delete()
    db.commit()


def upgrade_guest_to_user(
    db: Session, user: SysUser, username: str, display_name: str, password: str
) -> SysUser:
    """游客升级为正式用户"""
    if user.user_type != UserType.GUEST:
        raise BusinessException("仅游客可升级为正式用户")

    # 检查用户名是否已被占用
    existing = db.query(SysUser).filter(SysUser.username == username).first()
    if existing and existing.user_no != user.user_no:
        raise BusinessException(f"账号 '{username}' 已存在")

    user.username = username
    user.display_name = display_name
    user.password_hash = hash_password(password)
    user.user_type = UserType.USER
    db.commit()
    db.refresh(user)
    logger.info(f"Guest upgraded to user: user_no={user.user_no}, username={username}")
    return user


def update_display_name(db: Session, user: SysUser, display_name: str) -> SysUser:
    """修改显示名"""
    user.display_name = display_name
    db.commit()
    db.refresh(user)
    return user


def update_password(db: Session, user: SysUser, old_password: str, new_password: str) -> SysUser:
    """修改密码"""
    if not user.password_hash or not verify_password(old_password, user.password_hash):
        raise BusinessException("原密码错误")
    user.password_hash = hash_password(new_password)
    db.commit()
    db.refresh(user)
    return user


def login_by_phone(db: Session, phone: str, ip: Optional[str] = None) -> tuple[SysUser, str]:
    """
    通过手机号+短信验证码登录

    Returns:
        (user, token)

    Raises:
        BusinessException: 手机号未注册 / 账号被禁用
    """
    user = db.query(SysUser).filter(
        SysUser.phone == phone, SysUser.phone_verified == True
    ).first()
    if not user:
        raise BusinessException("该手机号未注册", 404)
    if user.status == "disabled":
        raise BusinessException("账号已被禁用", 403)
    if user.user_type == UserType.TOP:
        raise BusinessException("TOP 用户无法通过手机号登录", 400)

    token = _create_session(db, user.user_no, ip)
    user.last_login_at = datetime.now()
    db.commit()
    db.refresh(user)
    logger.info(f"Phone login: user_no={user.user_no}, phone={phone}")
    return user, token


def invalidate_user_sessions(db: Session, user_no: int):
    """使用户所有会话失效（禁用时调用）"""
    db.query(SysUserSession).filter(SysUserSession.user_no == user_no).delete()
    db.commit()


def _create_session(db: Session, user_no: int, ip: Optional[str] = None) -> str:
    """创建会话 Token"""
    token = uuid.uuid4().hex + uuid.uuid4().hex  # 64 位随机串

    session = SysUserSession(
        user_no=user_no,
        token=token,
        ip=ip,
    )
    db.add(session)

    # 会话数限制：普通用户最多 8 个
    user = db.query(SysUser).filter(SysUser.user_no == user_no).first()
    max_sessions = 1 if user and user.user_type == UserType.TOP else MAX_SESSIONS

    sessions = (
        db.query(SysUserSession)
        .filter(SysUserSession.user_no == user_no)
        .order_by(SysUserSession.last_active_at.desc())
        .all()
    )
    # 删除超出数量的旧会话
    for old_session in sessions[max_sessions - 1:]:
        db.delete(old_session)

    return token
