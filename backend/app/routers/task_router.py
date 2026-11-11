"""转写任务 API 路由"""

import asyncio
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.models.user import SysUser, UserType
from app.routers.auth_router import get_current_user_dep, get_optional_user_dep, TOKEN_COOKIE
from app.services.auth_service import get_current_user
from app.services.task_service import (
    create_task, run_transcribe_task, init_upload_task,
    finalize_upload, finalize_oss_upload, fail_upload_task,
    reset_task_for_retry, check_guest_daily_limit, _generate_docx,
    format_transcript,
)
from app.services.rate_limit_service import check_rate_limit
from app.services.quota_service import check_and_raise_if_quota_exceeded
from app.services.video_extractor_service import is_supported_url
from app.services import oss_service
from app.exceptions import BusinessException
from app.services.task_access_service import check_task_read_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["转写任务"])

# 单进程内防止同一任务重复提交优化请求，并向详情页暴露生成状态。
_running_optimization_tasks: set[str] = set()


class UploadHeartbeatRequest(BaseModel):
    """浏览器观察到的上传进度；直连模式以后端落盘大小为准。"""

    uploaded_bytes: int = Field(default=0, ge=0)


def _check_task_ownership(task: TranscribeTask, user: SysUser) -> None:
    """检查任务归属权限，非所有者且非管理员则拒绝"""
    if task.user_no != user.user_no and user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权访问该任务")


# —— 直连上传鉴权 ——
# 浏览器经家宽 IPv6（不同端口=跨源）直连时拿不到 HttpOnly Cookie，
# 改用 init 时下发的短时签名 token，作用域绑定单一 task_id。
UPLOAD_TOKEN_TTL_SECONDS = 3 * 3600


def _make_upload_token(task_id: str) -> str:
    """生成直连上传的一次性签名 token。"""
    secret = settings.storage.upload_direct_signing_secret
    expires_at = int(time.time()) + UPLOAD_TOKEN_TTL_SECONDS
    signature = hmac.new(
        secret.encode("utf-8"),
        f"{task_id}.{expires_at}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{expires_at}.{signature}"


def _verify_upload_token(task_id: str, token: str) -> bool:
    """校验直连上传 token（任务绑定 + 过期时间）。"""
    secret = settings.storage.upload_direct_signing_secret
    if not token or not secret:
        return False
    expires_str, _, signature = token.partition(".")
    try:
        expires_at = int(expires_str)
    except ValueError:
        return False
    if int(time.time()) > expires_at:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{task_id}.{expires_at}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _get_upload_user_optional(
    request: Request,
    db: Session = Depends(get_db),
) -> Optional[SysUser]:
    """上传端点专用：有 Cookie 就取用户，没有则返回 None（直连 token 模式）。"""
    token = request.cookies.get(TOKEN_COOKIE)
    if not token:
        return None
    return get_current_user(db, token)


def _authorize_upload(
    task: TranscribeTask,
    user: Optional[SysUser],
    token: Optional[str],
    task_id: str,
) -> None:
    """分片/完成端点鉴权：直连 token 或 Cookie 用户二选一。"""
    if token and _verify_upload_token(task_id, token):
        return
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    _check_task_ownership(task, user)


def _task_upload_paths(task: TranscribeTask) -> tuple[Path, Path, Path]:
    """返回任务上传目录、临时分片文件和最终文件路径。"""
    created_at = task.created_at or datetime.now()
    task_dir = (
        settings.storage.upload_dir
        / str(created_at.year)
        / f"{created_at.month:02d}"
        / f"{created_at.day:02d}"
        / task.task_id
    )
    file_ext = Path(task.original_filename).suffix.lower()
    final_path = task_dir / f"{task.task_id}{file_ext}"
    partial_path = task_dir / f"{task.task_id}{file_ext}.part"
    return task_dir, partial_path, final_path


def _cleanup_partial_upload(task: TranscribeTask) -> None:
    """清理尚未完成的分片文件和空任务目录。"""
    task_dir, partial_path, final_path = _task_upload_paths(task)
    partial_path.unlink(missing_ok=True)
    final_path.unlink(missing_ok=True)
    try:
        task_dir.rmdir()
    except OSError:
        pass


def _enforce_task_limits(db: Session, user: SysUser, asr_model: str = "doubao_v2") -> None:
    """任务提交前统一检查：速率限制 + 游客限制 + 配额"""
    check_rate_limit(db, user.user_no)

    # 每日次数限制（y2w ASR 任务不计入）
    need_phone = user.user_type != UserType.TOP and not (user.phone and user.phone_verified)
    if user.user_type == UserType.GUEST or need_phone:
        check_guest_daily_limit(db, user.user_no, is_guest=user.user_type == UserType.GUEST, asr_model=asr_model)
    check_and_raise_if_quota_exceeded(db, user.user_no, asr_model=asr_model)


@router.post("/upload/init", summary="初始化上传任务（第一步）")
async def upload_init(
    filename: str = Query(..., description="原始文件名"),
    file_size: int = Query(..., description="文件大小(字节)"),
    asr_model: str = Query("doubao_v2", description="ASR 模型: doubao_v2 / mimo_asr"),
    use_oss: bool = Query(False, description="是否使用 OSS 直传加速"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    初始化上传任务：创建 UPLOADING 状态的任务记录

    前端先调用此接口获取 task_id，再通过 /upload/{task_id}/file 上传文件内容。
    任务立即出现在列表中，状态为"上传中"。
    """
    logger.info(f"初始化上传: {filename}, size={file_size}, asr_model={asr_model}, use_oss={use_oss}")
    # 校验文件格式
    ext = Path(filename).suffix.lower()
    if ext not in settings.supported_formats.all_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}，支持: {settings.supported_formats.all_extensions}",
        )

    # 校验文件大小
    max_size = settings.storage.max_file_size_mb * 1024 * 1024
    if file_size > max_size:
        raise HTTPException(
            status_code=400,
            detail=f"文件大小 {file_size / 1024 / 1024:.1f}MB 超过限制 {settings.storage.max_file_size_mb}MB",
        )

    _enforce_task_limits(db, user, asr_model=asr_model)

    # 判断是否使用 OSS 直传模式（需要用户开启 + 后端已配置 OSS）
    if use_oss and settings.oss.is_configured:
        logger.info(f"OSS direct upload init: filename={filename}, size={file_size}, bucket={settings.oss.bucket_name}")
        # 先创建任务（不传 oss_key），让它生成 task_id
        task = init_upload_task(
            db=db,
            original_filename=filename,
            file_size=file_size,
            task_type=TaskType.UPLOAD,
            user_no=user.user_no,
            asr_model=asr_model,
            use_oss=True,
        )
        # 生成 OSS key 和预签名上传 URL
        oss_key = oss_service.generate_object_key(task.task_id, filename)
        oss_upload_url = oss_service.generate_signed_put_url(oss_key, expires=3600)
        # 回填 oss_key 到任务记录
        task.oss_key = oss_key
        db.commit()

        logger.info(f"OSS上传任务创建完成: task_id={task.task_id}")
        return {
            "task_id": task.task_id,
            "status": task.status.value,
            "message": "上传任务已初始化，请直传文件到 OSS",
            "oss_upload_url": oss_upload_url,
            "oss_key": oss_key,
        }

    # 普通模式：创建 UPLOADING 状态的占位任务
    task = init_upload_task(
        db=db,
        original_filename=filename,
        file_size=file_size,
        task_type=TaskType.UPLOAD,
        user_no=user.user_no,
        asr_model=asr_model,
        use_oss=False,
    )

    logger.info(f"上传任务创建完成: task_id={task.task_id}")
    response = {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "上传任务已初始化，请开始上传文件",
        "chunk_size": settings.storage.upload_chunk_size_mb * 1024 * 1024,
        "chunk_max_retries": settings.storage.upload_chunk_max_retries,
    }
    # 直连上传加速：把带 token 的家宽直连基地址交给前端，前端优先走它
    if settings.storage.direct_upload_enabled:
        direct_base = settings.storage.upload_direct_base.strip().rstrip("/")
        response["direct_upload_base"] = f"{direct_base}/api/tasks/upload/{task.task_id}"
        response["direct_upload_token"] = _make_upload_token(task.task_id)
    return response


@router.post("/upload/{task_id}/chunk", summary="上传文件分片")
async def upload_file_chunk(
    task_id: str,
    request: Request,
    chunk_index: int = Query(..., ge=0, description="从 0 开始的分片序号"),
    chunk_offset: int = Query(..., ge=0, description="分片在文件中的起始字节"),
    chunk_size: int = Query(..., gt=0, description="当前分片字节数"),
    token: Optional[str] = Query(None, description="直连上传 token（跨端口直连时使用）"),
    user: Optional[SysUser] = Depends(_get_upload_user_optional),
    db: Session = Depends(get_db),
):
    """顺序接收文件分片；只有服务端完整落盘后才确认该分片。"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.UPLOADING:
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}")
    _authorize_upload(task, user, token, task_id)

    configured_chunk_size = settings.storage.upload_chunk_size_mb * 1024 * 1024
    total_size = int(task.file_size or 0)
    expected_offset = chunk_index * configured_chunk_size
    expected_size = min(configured_chunk_size, max(0, total_size - expected_offset))
    if chunk_offset != expected_offset or chunk_size != expected_size:
        raise HTTPException(status_code=400, detail="分片参数不正确，请重新上传")
    if chunk_size > configured_chunk_size or chunk_offset + chunk_size > total_size:
        raise HTTPException(status_code=400, detail="分片超出文件范围")

    task_dir, partial_path, _ = _task_upload_paths(task)
    task_dir.mkdir(parents=True, exist_ok=True)
    current_size = partial_path.stat().st_size if partial_path.exists() else 0
    expected_end = chunk_offset + chunk_size

    # 上一次响应丢失时，同一分片可能已经落盘；读完重试请求后直接确认。
    if current_size == expected_end:
        received = 0
        async for data in request.stream():
            received += len(data)
        if received != chunk_size:
            raise HTTPException(status_code=400, detail="重试分片大小不正确")
        task.upload_received_bytes = current_size
        task.updated_at = datetime.now()
        db.commit()
        return {
            "task_id": task_id,
            "chunk_index": chunk_index,
            "received_size": current_size,
            "total_size": total_size,
        }

    if current_size < chunk_offset or current_size > expected_end:
        raise HTTPException(
            status_code=409,
            detail=f"分片顺序不正确，服务端已接收 {current_size} 字节",
        )

    # 上一次传输若在当前分片中途断开，先回退到该分片起点再重传。
    if current_size > chunk_offset:
        with open(partial_path, "r+b") as f:
            f.truncate(chunk_offset)

    received = 0
    try:
        with open(partial_path, "ab") as f:
            async for data in request.stream():
                if not data:
                    continue
                received += len(data)
                if received > chunk_size:
                    raise HTTPException(status_code=400, detail="分片大小超过声明值")
                f.write(data)
        if received != chunk_size:
            raise HTTPException(status_code=400, detail="分片上传不完整")
    except Exception:
        if partial_path.exists():
            with open(partial_path, "r+b") as f:
                f.truncate(chunk_offset)
        raise

    task.upload_received_bytes = expected_end
    task.updated_at = datetime.now()
    db.commit()
    logger.info(
        f"分片上传完成: task_id={task_id}, chunk={chunk_index}, "
        f"received={expected_end}/{total_size}"
    )
    return {
        "task_id": task_id,
        "chunk_index": chunk_index,
        "received_size": expected_end,
        "total_size": total_size,
    }


@router.post("/upload/{task_id}/complete", summary="完成分片上传")
async def complete_chunked_upload(
    background_tasks: BackgroundTasks,
    task_id: str,
    token: Optional[str] = Query(None, description="直连上传 token（跨端口直连时使用）"),
    user: Optional[SysUser] = Depends(_get_upload_user_optional),
    db: Session = Depends(get_db),
):
    """校验已落盘文件大小，原子完成上传并启动转写。"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _authorize_upload(task, user, token, task_id)

    _, partial_path, final_path = _task_upload_paths(task)
    if task.status != TaskStatus.UPLOADING:
        if task.status in {
            TaskStatus.PENDING,
            TaskStatus.QUEUED,
            TaskStatus.PROCESSING,
            TaskStatus.COMPLETED,
        } and final_path.exists():
            return {"task_id": task_id, "status": task.status.value, "message": "上传已完成"}
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}")

    source_path = partial_path if partial_path.exists() else final_path
    actual_size = source_path.stat().st_size if source_path.exists() else 0
    if actual_size != task.file_size:
        raise HTTPException(
            status_code=400,
            detail=f"文件尚未上传完整，期望 {task.file_size} 字节，实际 {actual_size} 字节",
        )

    if source_path == partial_path:
        partial_path.replace(final_path)
    finalize_upload(db, task_id, str(final_path), actual_size)
    background_tasks.add_task(run_transcribe_task, task_id)
    logger.info(f"分片上传完成: task_id={task_id}, size={actual_size}, status=PENDING")
    return {"task_id": task_id, "status": "pending", "message": "文件上传成功，转写任务已创建"}


@router.post("/upload/{task_id}/file", summary="上传文件内容（第二步）")
async def upload_file_content(
    background_tasks: BackgroundTasks,
    task_id: str,
    request: Request,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    上传文件内容：接收文件并保存，完成后自动开始转写

    前端通过 XMLHttpRequest 上传以获取进度回调。
    上传成功后任务状态从 UPLOADING → PENDING → PROCESSING。
    上传失败后任务状态变为 FAILED，并记录失败原因。
    """
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.UPLOADING:
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}，期望: uploading")
    _check_task_ownership(task, user)
    logger.info(f"上传文件: task_id={task_id}, filename={task.original_filename}")

    settings.storage.ensure_dirs()
    task_upload_dir, _, file_path = _task_upload_paths(task)
    task_upload_dir.mkdir(parents=True, exist_ok=True)
    max_size = settings.storage.max_file_size_mb * 1024 * 1024

    try:
        # 直接将请求体流式写入最终文件，避免 multipart 先落临时文件后再复制一次。
        actual_size = 0
        with open(file_path, "wb") as f:
            async for chunk in request.stream():
                if not chunk:
                    continue
                actual_size += len(chunk)
                if actual_size > max_size:
                    raise HTTPException(status_code=400, detail="文件大小超过限制")
                f.write(chunk)

        if actual_size != task.file_size:
            raise HTTPException(
                status_code=400,
                detail=f"上传文件不完整，期望 {task.file_size} 字节，实际 {actual_size} 字节，请重新上传",
            )

        # 上传完成，更新任务为 PENDING
        finalize_upload(db, task_id, str(file_path), actual_size)
        logger.info(f"文件上传完成: task_id={task_id}, size={actual_size}")

        # 提交后台转写任务
        background_tasks.add_task(run_transcribe_task, task_id)

        return {
            "task_id": task_id,
            "status": "pending",
            "message": "文件上传成功，转写任务已创建",
        }

    except HTTPException as e:
        if file_path.exists():
            file_path.unlink(missing_ok=True)
        try:
            task_upload_dir.rmdir()
        except OSError:
            pass
        if task.status == TaskStatus.UPLOADING:
            fail_upload_task(db, task_id, e.detail)
        raise
    except Exception as e:
        logger.error(f"Upload failed for task {task_id}: {type(e).__name__}: {e}", exc_info=True)
        if file_path.exists():
            file_path.unlink(missing_ok=True)
        try:
            task_upload_dir.rmdir()
        except OSError:
            pass
        fail_upload_task(db, task_id, "上传失败，请稍后重试")
        raise BusinessException("上传失败，请稍后重试")


@router.post("/upload/{task_id}/finalize-oss", summary="OSS 直传完成后最终确认")
async def finalize_oss(
    background_tasks: BackgroundTasks,
    task_id: str,
    oss_key: str = Query(..., description="OSS 对象 key，用于校验"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    OSS 直传完成后，前端调用此接口通知后端开始处理。

    后端校验 oss_key 与任务记录一致，然后将状态从 UPLOADING → PENDING，
    并触发后台转写任务。
    """
    logger.info(f"OSS上传确认: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.UPLOADING:
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}，期望: uploading")
    _check_task_ownership(task, user)
    if task.oss_key != oss_key:
        logger.warning(f"OSS key mismatch for task {task_id}: expected={task.oss_key}, got={oss_key}")
        raise HTTPException(status_code=400, detail="oss_key 不匹配")

    try:
        oss_size = await asyncio.to_thread(oss_service.get_object_size, task.oss_key)
    except Exception as e:
        logger.warning(f"OSS对象校验失败: task_id={task_id}, oss_key={task.oss_key}, error={e}")
        raise HTTPException(status_code=400, detail="OSS文件不存在或暂不可读取，请重新确认")
    if oss_size != task.file_size:
        logger.warning(
            f"OSS对象大小不一致: task_id={task_id}, expected={task.file_size}, actual={oss_size}"
        )
        raise HTTPException(
            status_code=400,
            detail=f"OSS文件大小不一致，期望 {task.file_size} 字节，实际 {oss_size} 字节",
        )

    logger.info(f"OSS finalize: {task_id}, oss_key={oss_key}, file={task.original_filename}, size={task.file_size}")
    finalize_oss_upload(db, task_id)

    # 提交后台转写任务
    background_tasks.add_task(run_transcribe_task, task_id)

    return {
        "task_id": task_id,
        "status": "pending",
        "message": "OSS 文件上传已确认，转写任务已启动",
    }


@router.post("/{task_id}/cancel", summary="取消进行中的任务")
async def cancel_task(
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    取消进行中的任务：将 UPLOADING/PENDING/QUEUED/PROCESSING 状态的任务标记为 FAILED

    - 上传中 (uploading): 取消上传
    - 等待中 (pending): 取消排队
    - 排队中 (queued): 取消排队
    - 转写中 (processing): 取消转写（后台任务会检测到并停止）
    """
    logger.info(f"取消任务: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    cancellable_statuses = {TaskStatus.UPLOADING, TaskStatus.PENDING, TaskStatus.QUEUED, TaskStatus.PROCESSING}
    if task.status not in cancellable_statuses:
        raise HTTPException(status_code=400, detail=f"只能取消进行中的任务，当前状态: {task.status.value}")
    _check_task_ownership(task, user)

    # 根据当前状态生成不同的取消原因
    cancel_reasons = {
        TaskStatus.UPLOADING: "用户取消上传",
        TaskStatus.PENDING: "用户取消任务",
        TaskStatus.QUEUED: "用户取消排队",
        TaskStatus.PROCESSING: "用户取消转写",
    }
    reason = cancel_reasons.get(task.status, "用户取消任务")
    if task.status == TaskStatus.UPLOADING:
        _cleanup_partial_upload(task)
    logger.info(f"Task cancelled: {task_id}, status={task.status.value}, reason={reason}, user={user.username}")
    fail_upload_task(db, task_id, reason)

    return {
        "task_id": task_id,
        "status": "failed",
        "message": f"任务已取消（{reason}）",
    }


@router.post("/{task_id}/heartbeat", summary="任务心跳")
async def task_heartbeat(
    task_id: str,
    payload: UploadHeartbeatRequest | None = None,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """上传期间报告进度；只有观察到字节数变化时才刷新存活时间。"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _check_task_ownership(task, user)
    if task.status != TaskStatus.UPLOADING:
        return {"task_id": task_id, "status": task.status.value, "message": "非上传任务，忽略进度心跳"}

    previous_bytes = int(task.upload_received_bytes or 0)
    if task.use_oss:
        observed_bytes = min(int(payload.uploaded_bytes if payload else 0), int(task.file_size or 0))
        progress_changed = observed_bytes > previous_bytes
    else:
        _, partial_path, final_path = _task_upload_paths(task)
        observed_bytes = max(
            partial_path.stat().st_size if partial_path.exists() else 0,
            final_path.stat().st_size if final_path.exists() else 0,
        )
        # 分片重试会回退文件，因此减少也代表真实的服务端上传活动。
        progress_changed = observed_bytes != previous_bytes

    if progress_changed:
        task.upload_received_bytes = observed_bytes
        task.updated_at = datetime.now()
        db.commit()
        logger.debug(
            f"上传进度更新: task_id={task_id}, bytes={observed_bytes}/{task.file_size}, oss={task.use_oss}"
        )
        message = "上传进度已更新"
    else:
        message = "上传字节数未变化，不刷新存活时间"

    return {
        "task_id": task_id,
        "status": task.status.value,
        "uploaded_bytes": observed_bytes,
        "progress_updated": progress_changed,
        "message": message,
    }


@router.post("/{task_id}/retry", summary="重试失败的任务")
async def retry_task(
    background_tasks: BackgroundTasks,
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    重试失败的任务：重置任务状态并重新提交到处理流水线

    - URL 任务：从 source_url 重新下载视频
    - 上传任务：使用已上传的文件重新处理
    - 仅支持 status=FAILED 的任务
    """
    logger.info(f"重试任务: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _check_task_ownership(task, user)

    try:
        reset_task_for_retry(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    background_tasks.add_task(run_transcribe_task, task_id)

    logger.info(f"Task retry submitted: {task_id}, type={task.task_type.value}, user={user.username}")

    return {
        "task_id": task_id,
        "status": "pending",
        "message": "任务已重新提交，正在处理中",
    }


@router.post("/url", summary="通过视频网址创建转写任务")
async def submit_url(
    background_tasks: BackgroundTasks,
    url: str = Query(..., description="视频网页地址，如 Bilibili 视频链接"),
    asr_model: str = Query("doubao_v2", description="ASR 模型: doubao_v2 / mimo_asr"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    通过视频网页地址创建转写任务

    - 支持 Bilibili 等视频网站
    - 系统自动提取视频并转写
    """
    logger.info(f"URL转写: {url}, asr_model={asr_model}")
    # 校验 URL 格式
    if not url or not url.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=400,
            detail="请输入有效的视频网址，需以 http:// 或 https:// 开头",
        )

    # 校验支持的网站
    if not is_supported_url(url):
        raise HTTPException(
            status_code=400,
            detail=f"暂不支持该视频网站，目前支持: Bilibili (bilibili.com, b23.tv)",
        )

    _enforce_task_limits(db, user, asr_model=asr_model)

    # 创建占位任务记录（文件路径待视频提取后更新）
    placeholder_path = str(settings.storage.upload_dir / "pending" / f"url_{asyncio.get_event_loop().time()}")
    task = create_task(
        db=db,
        original_filename="pending_url_extract",
        file_path=placeholder_path,
        file_size=0,
        task_type=TaskType.URL,
        source_url=url,
        user_no=user.user_no,
        asr_model=asr_model,
    )

    # 提交后台任务处理
    background_tasks.add_task(run_transcribe_task, task.task_id)
    logger.info(f"URL任务创建完成: task_id={task.task_id}")

    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "视频提取任务已创建，正在提取中",
    }


@router.get("/list", summary="获取转写任务列表")
async def list_tasks(
    status: Optional[str] = Query(None, description="按状态筛选: uploading/pending/processing/completed/failed"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取转写任务列表，支持分页和状态筛选"""
    logger.info(f"获取任务列表: status={status}, page={page}, page_size={page_size}")
    query = db.query(TranscribeTask)

    # 普通用户只能查看自己的任务
    if user.user_type not in (UserType.ADMIN, UserType.TOP):
        query = query.filter(TranscribeTask.user_no == user.user_no)

    if status:
        try:
            status_enum = TaskStatus(status)
            query = query.filter(TranscribeTask.status == status_enum)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"无效的状态值: {status}")

    total = query.count()
    tasks = query.order_by(TranscribeTask.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()

    # 管理员查看所有任务时，附带用户信息
    is_admin = user.user_type in (UserType.ADMIN, UserType.TOP)
    user_map = {}
    if is_admin:
        user_nos = list({t.user_no for t in tasks if t.user_no is not None})
        if user_nos:
            users = db.query(SysUser).filter(SysUser.user_no.in_(user_nos)).all()
            user_map = {u.user_no: u for u in users}

    def _build_item(task):
        item = task.to_dict()
        if is_admin and task.user_no is not None:
            u = user_map.get(task.user_no)
            item["user_display_name"] = (u.display_name or u.username) if u else None
            item["user_username"] = u.username if u else None
        return item

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_build_item(task) for task in tasks],
    }


@router.get("/{task_id}", summary="获取转写任务详情")
async def get_task(
    task_id: str,
    lib_id: Optional[int] = Query(None, description="文档库ID（从公共库访问时传入）"),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    """获取指定任务的详细信息"""
    logger.info(f"获取任务详情: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    check_task_read_access(task, user, db, lib_id)

    result = task.to_dict()
    from app.models.note import TaskNote

    has_notes = db.query(TaskNote.id).filter(TaskNote.task_id == task_id).first() is not None

    # 如果任务完成，读取转写文本内容
    if task.status == TaskStatus.COMPLETED and task.result_path:
        result_dir = Path(task.result_path)

        # 读取原始转写文本
        txt_file = result_dir / "transcript.txt"
        if txt_file.exists():
            result["transcript"] = txt_file.read_text(encoding="utf-8")

        # 读取优化后文本
        opt_file = result_dir / "optimized.txt"
        if opt_file.exists():
            result["optimized_text"] = opt_file.read_text(encoding="utf-8")
            result["optimized_updated_at"] = datetime.fromtimestamp(
                opt_file.stat().st_mtime
            ).isoformat()

        # 读取带时间戳数据
        json_file = result_dir / "utterances.json"
        if json_file.exists():
            result["utterances"] = json.loads(json_file.read_text(encoding="utf-8"))

        # 新任务直接读取已固化的排版文本；旧任务在读取时即时生成，保持兼容。
        formatted_file = result_dir / "transcript_formatted.txt"
        if formatted_file.exists():
            result["formatted_transcript"] = formatted_file.read_text(encoding="utf-8")
        elif result.get("transcript"):
            result["formatted_transcript"] = format_transcript(
                result["transcript"], result.get("utterances")
            )

    result["content_availability"] = {
        "note": has_notes,
        "optimized": bool((result.get("optimized_text") or "").strip()),
        "raw": bool((result.get("transcript") or "").strip()),
        "utterances": bool(result.get("utterances")),
    }
    result["optimization_status"] = (
        "processing" if task_id in _running_optimization_tasks else "idle"
    )

    return result


def _build_note_download(task: TranscribeTask, db: Session) -> Response:
    """把任务下的笔记拼成一份 Markdown 下载。

    单篇时就是笔记原文（与笔记面板里那个「下载」完全一致）；多篇按笔记栏的顺序
    用 `---` 分隔拼接，不额外插标题 —— 笔记自己通常已经带 Markdown 标题。
    """
    from app.models.note import TaskNote

    notes = (
        db.query(TaskNote)
        .filter(TaskNote.task_id == task.task_id)
        .order_by(TaskNote.sort_order.asc(), TaskNote.id.asc())
        .all()
    )
    content = "\n\n---\n\n".join(
        note.content.strip() for note in notes if note.content and note.content.strip()
    )
    if not content:
        raise HTTPException(status_code=404, detail="该任务暂无笔记")

    raw_title = task.smart_title or Path(task.original_filename).stem or "任务"
    safe_title = re.sub(r'[<>:"/\\|?*\r\n]+', "_", raw_title).strip(" ._") or "任务"
    filename = f"{safe_title}_笔记.md"
    return Response(
        content=content.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/{task_id}/download/{format}", summary="下载转写结果")
async def download_result(
    task_id: str,
    format: str,
    lib_id: Optional[int] = Query(None, description="文档库ID（从公共库访问时传入）"),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
):
    """
    下载转写结果文件

    - format: txt (= docx) / optimized (= docx) / srt / md / json / note (= md, 现读数据库)
    """
    logger.info(f"下载结果: task_id={task_id}, format={format}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    check_task_read_access(task, user, db, lib_id)

    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="任务未完成，无法下载")

    # 笔记存在库里而不是结果目录里，单独走一条分支，不参与下面的文件落盘逻辑。
    if format == "note":
        return _build_note_download(task, db)

    result_dir = Path(task.result_path)

    format_map = {
        "txt": ("transcript.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "optimized": ("optimized.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "srt": ("transcript.srt", "text/srt"),
        "md": ("transcript.md", "text/markdown"),
        "json": ("utterances.json", "application/json"),
    }

    if format not in format_map:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的导出格式: {format}，可选: {list(format_map.keys())}",
        )

    filename, media_type = format_map[format]
    file_path = result_dir / filename

    # 原始转写文档始终按当前规则生成，旧任务也能获得逐句、自然分段的排版。
    if format == "txt":
        raw_file = result_dir / "transcript.txt"
        if raw_file.exists():
            formatted_file = result_dir / "transcript_formatted.txt"
            if formatted_file.exists():
                document_text = formatted_file.read_text(encoding="utf-8")
            else:
                utterances = []
                json_file = result_dir / "utterances.json"
                if json_file.exists():
                    utterances = json.loads(json_file.read_text(encoding="utf-8"))
                document_text = format_transcript(
                    raw_file.read_text(encoding="utf-8"), utterances
                )
                formatted_file.write_text(document_text, encoding="utf-8")

            needs_generation = (
                not file_path.exists()
                or formatted_file.stat().st_mtime_ns > file_path.stat().st_mtime_ns
            )
            if needs_generation:
                title = task.smart_title or Path(task.original_filename).stem
                _generate_docx(document_text, str(file_path), title=title)
                logger.info(f"Generated formatted transcript document for task {task_id}")

    # 兼容旧任务：如果没有优化文本 docx，现场转换并存储。
    if not file_path.exists() and format == "optimized":
        legacy_txt = result_dir / "optimized.txt"
        if legacy_txt.exists():
            title = task.smart_title or Path(task.original_filename).stem
            _generate_docx(legacy_txt.read_text(encoding="utf-8"), str(file_path), title=title)
            logger.info(f"Migrated optimized.txt to {filename} for task {task_id}")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {filename}")

    label_map = {
        "txt": ("原始转写", ".docx"),
        "optimized": ("优化文本", ".docx"),
        "srt": ("字幕", ".srt"),
        "md": ("转写结果", ".md"),
        "json": ("时间轴", ".json"),
    }
    label, ext = label_map[format]
    download_name = f"{Path(task.original_filename).stem}_{label}{ext}"
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=download_name,
    )


@router.post("/{task_id}/retry-optimization", summary="重试生成优化文本")
async def retry_optimization(
    task_id: str,
    background_tasks: BackgroundTasks,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    重新生成优化文本：无论优化文本是否已存在，都沿用首次生成的预处理链路重新调用 LLM

    - 仅支持 status=COMPLETED 的任务
    - 需要有原始转写文本（transcript.txt）
    - 直接以原始转写作为输入，与首次生成保持一致
    - 生成成功后原子替换旧优化文本；失败时保留旧结果
    """
    logger.info(f"重试优化文本: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _check_task_ownership(task, user)

    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="只能对已完成的任务重试优化文本")

    if not task.result_path:
        raise HTTPException(status_code=400, detail="任务缺少转写结果，无法重试")

    result_dir = Path(task.result_path)
    transcript_file = result_dir / "transcript.txt"
    if not transcript_file.exists():
        raise HTTPException(status_code=400, detail="原始转写文本不存在，无法重试")

    if task_id in _running_optimization_tasks:
        raise HTTPException(status_code=409, detail="优化文本正在重新生成，请勿重复提交")

    optimized_file = result_dir / "optimized.txt"
    _running_optimization_tasks.add(task_id)

    async def _do_optimize():
        from app.services.llm_service import LLMTextService

        temp_suffix = uuid4().hex
        temp_opt_path = result_dir / f"optimized.{temp_suffix}.tmp"
        temp_md_path = result_dir / f"transcript.{temp_suffix}.tmp"
        try:
            transcript = transcript_file.read_text(encoding="utf-8")
            if not transcript.strip():
                logger.warning(f"[{task_id}] Transcript is empty, skip optimization")
                return

            logger.info(f"[{task_id}] Retrying text optimization, transcript_len={len(transcript)}...")
            llm_service = LLMTextService()

            optimized_text = await llm_service.optimize_text(transcript)

            if optimized_text and optimized_text.strip():
                # 先写临时文件再原子替换，生成失败时不会破坏旧结果。
                temp_opt_path.write_text(optimized_text, encoding="utf-8")
                temp_opt_path.replace(optimized_file)

                # Markdown 与优化文本同步更新，避免重新生成后导出旧内容。
                md_path = result_dir / "transcript.md"
                formatted_file = result_dir / "transcript_formatted.txt"
                if formatted_file.exists():
                    markdown_transcript = formatted_file.read_text(encoding="utf-8")
                else:
                    utterances = []
                    json_file = result_dir / "utterances.json"
                    if json_file.exists():
                        utterances = json.loads(json_file.read_text(encoding="utf-8"))
                    markdown_transcript = format_transcript(transcript, utterances)
                md_content = (
                    f"# 转写结果\n\n## 原始转写\n\n{markdown_transcript}\n"
                    f"\n## 优化后文本\n\n{optimized_text}\n"
                )
                temp_md_path.write_text(md_content, encoding="utf-8")
                temp_md_path.replace(md_path)

                # optimized.docx 是按需生成的缓存，重新生成后必须失效。
                (result_dir / "optimized.docx").unlink(missing_ok=True)

                # 正文变化后同步所有关联文档条目的全文索引。
                from app.database import SessionLocal
                from app.services.document_search_service import sync_search_task
                search_db = SessionLocal()
                try:
                    sync_search_task(search_db, task_id)
                finally:
                    search_db.close()

                logger.info(f"[{task_id}] Text optimization retry succeeded, saved to {optimized_file}")
            else:
                logger.warning(f"[{task_id}] Text optimization returned empty result")
        except Exception as e:
            logger.error(f"[{task_id}] Text optimization retry failed: {type(e).__name__}: {e}", exc_info=True)
        finally:
            temp_opt_path.unlink(missing_ok=True)
            temp_md_path.unlink(missing_ok=True)
            _running_optimization_tasks.discard(task_id)

    background_tasks.add_task(_do_optimize)

    return {
        "task_id": task_id,
        "optimization_status": "processing",
        "message": "优化文本重新生成中，请稍后刷新页面查看",
    }


@router.post("/{task_id}/retry-smart-title", summary="重试生成智能标题")
async def retry_smart_title(
    task_id: str,
    background_tasks: BackgroundTasks,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    重试生成智能标题：当智能标题为空时，重新调用 LLM 生成智能标题

    - 仅支持 status=COMPLETED 的任务
    - 需要有原始转写文本（transcript.txt）
    """
    logger.info(f"重试智能标题: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _check_task_ownership(task, user)

    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="只能对已完成的任务重试智能标题")

    if task.smart_title and task.smart_title.strip():
        raise HTTPException(status_code=400, detail="智能标题已存在，无需重试")

    if not task.result_path:
        raise HTTPException(status_code=400, detail="任务缺少转写结果，无法重试")

    result_dir = Path(task.result_path)
    transcript_file = result_dir / "transcript.txt"
    if not transcript_file.exists():
        raise HTTPException(status_code=400, detail="原始转写文本不存在，无法重试")

    async def _do_generate_title():
        from app.services.llm_service import LLMTextService

        try:
            transcript = transcript_file.read_text(encoding="utf-8")
            if not transcript.strip():
                logger.warning(f"[{task_id}] Transcript is empty, skip smart title generation")
                return

            logger.info(f"[{task_id}] Retrying smart title generation, transcript_len={len(transcript)}...")
            llm_service = LLMTextService()
            smart_title = await llm_service.generate_title(transcript)

            if smart_title and smart_title.strip():
                # 重新打开数据库会话更新
                from app.database import SessionLocal
                update_db = SessionLocal()
                try:
                    update_task = update_db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
                    if update_task:
                        update_task.smart_title = smart_title
                        from app.models.document import DocItem, TitleType
                        smart_items = update_db.query(DocItem).filter(
                            DocItem.task_id == task_id,
                            DocItem.title_type == TitleType.SMART,
                        ).all()
                        for smart_item in smart_items:
                            smart_item.title = smart_title
                        update_db.commit()
                        from app.services.document_search_service import sync_search_task
                        sync_search_task(update_db, task_id)
                        logger.info(f"[{task_id}] Smart title retry succeeded: {smart_title}")
                finally:
                    update_db.close()
            else:
                logger.warning(f"[{task_id}] Smart title generation returned empty result")
        except Exception as e:
            logger.error(f"[{task_id}] Smart title retry failed: {type(e).__name__}: {e}", exc_info=True)

    background_tasks.add_task(_do_generate_title)

    return {
        "task_id": task_id,
        "message": "智能标题重新生成中，请稍后刷新页面查看",
    }


@router.delete("/{task_id}", summary="删除转写任务")
async def delete_task(
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """删除转写任务及其文件"""
    logger.info(f"删除任务: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    _check_task_ownership(task, user)

    # 删除关联的文档库条目（如果存在）
    from app.models.document import DocItem, DocLibrary
    from app.models.note import TaskNote
    from app.models.reading_history import ReadingHistory
    db.query(TaskNote).filter(TaskNote.task_id == task_id).delete(synchronize_session=False)
    db.query(ReadingHistory).filter(ReadingHistory.task_id == task_id).delete(synchronize_session=False)
    doc_items = db.query(DocItem).filter(DocItem.task_id == task_id).all()
    for di in doc_items:
        # 清理封面文件
        if di.cover_path:
            import os as _os
            if _os.path.exists(di.cover_path):
                try:
                    _os.remove(di.cover_path)
                except OSError:
                    pass
        # 更新文档库的 doc_count
        lib = db.query(DocLibrary).filter(DocLibrary.id == di.library_id).first()
        if lib:
            lib.doc_count = max(0, (lib.doc_count or 1) - 1)
        db.delete(di)

    # 删除关联文件
    for path_str in [task.file_path, task.audio_path, task.result_path]:
        if path_str:
            path = Path(path_str)
            if path.is_file():
                path.unlink(missing_ok=True)
            elif path.is_dir():
                import shutil
                shutil.rmtree(path, ignore_errors=True)

    # 删除数据库记录
    db.delete(task)
    db.commit()
    from app.services.document_search_service import delete_search_task
    delete_search_task(task_id)
    logger.info(f"任务已删除: task_id={task_id}")

    return {"message": f"任务 {task_id} 已删除"}

