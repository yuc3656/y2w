"""转写任务 API 路由"""

import asyncio
import json
import logging
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryFile
from time import monotonic
from typing import Optional
from urllib.parse import quote
from uuid import uuid4

import anyio
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.models.user import SysUser, UserType
from app.routers.auth_router import get_current_user_dep, get_optional_user_dep
from app.services.task_execution import Attempt
from app.services.search_jobs import enqueue_search
from app.services.quota_service import release_quota
from app.services.task_service import (
    create_task, run_transcribe_task, init_upload_task,
    finalize_upload, cleanup_oss_file,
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
    for path in (partial_path, final_path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("[%s] 无法清理上传文件 %s", task.task_id, path, exc_info=True)
    try:
        task_dir.rmdir()
    except OSError:
        pass


def _record_upload_progress(db: Session, task: TranscribeTask, size: int) -> None:
    if not Attempt(task.task_id, task.attempt_no).update(db, TaskStatus.UPLOADING, upload_received_bytes=size):
        db.rollback()
        raise HTTPException(status_code=409, detail="上传已结束，请刷新任务列表")
    db.commit()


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
    file_size: int = Query(..., gt=0, description="文件大小(字节)"),
    asr_model: str = Query("doubao_v2", description="ASR 模型: doubao_v2 / mimo_asr"),
    use_oss: bool = Query(False, description="是否使用 OSS 直传加速"),
    multipart: bool = False,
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
    if use_oss and settings.oss.is_configured and await asyncio.to_thread(oss_service.budget_allows, file_size):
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
        part_size = settings.storage.upload_chunk_size_mb * 1024 * 1024
        if multipart and file_size > part_size:
            # Keep old clients and small files on single PUT. Persist geometry for retries.
            part_size = max(part_size, (file_size + 9999) // 10000)
            attempt = Attempt(task.task_id, task.attempt_no)
            db.close()
            try:
                upload_id = await _oss_call(oss_service.begin_parts, oss_key)
            except HTTPException:
                attempt.fail(db, TaskStatus.UPLOADING, "OSS 分片初始化失败")
                db.commit()
                raise
            try:
                if not attempt.update(db, TaskStatus.UPLOADING, oss_key=oss_key,
                                      oss_upload_id=upload_id, oss_part_size=part_size):
                    raise HTTPException(409, "上传已结束")
                db.commit()
            except Exception:
                db.rollback()
                await asyncio.to_thread(oss_service.abort_parts, oss_key, upload_id)
                raise
            return {"task_id": task.task_id, "status": "uploading", "oss_multipart": True,
                    "part_size": part_size, "chunk_max_retries": settings.storage.upload_chunk_max_retries}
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
    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "上传任务已初始化，请开始上传文件",
        "local_fallback": use_oss,
        "chunk_size": settings.storage.upload_chunk_size_mb * 1024 * 1024,
        "chunk_max_retries": settings.storage.upload_chunk_max_retries,
    }


def _append_chunk(bind, attempt: Attempt, incoming, chunk_offset: int, expected_end: int):
    # 将锁定、追加文件和进度提交放在同一个工作线程中，避免主循环等待被占用的行锁。
    with _result_lock(attempt.task_id), Session(bind=bind) as db:
        task = attempt.rows(db, TaskStatus.UPLOADING).with_for_update().one_or_none()
        if task is None:
            raise HTTPException(status_code=409, detail="上传已结束，请刷新任务列表")
        task_dir, partial_path, _ = _task_upload_paths(task)
        task_dir.mkdir(parents=True, exist_ok=True)
        current_size = partial_path.stat().st_size if partial_path.exists() else 0
        if not chunk_offset <= current_size <= expected_end:
            raise HTTPException(status_code=409, detail=f"分片顺序不正确，服务端已接收 {current_size} 字节")
        # 响应丢失时重复确认。若上次进程写到一半中断，只回退本片。
        if current_size < expected_end:
            incoming.seek(0)
            with partial_path.open("ab") as output:
                output.truncate(chunk_offset)
                shutil.copyfileobj(incoming, output)
        _record_upload_progress(db, task, expected_end)


@router.post("/upload/{task_id}/chunk", summary="上传文件分片")
async def upload_file_chunk(
    task_id: str,
    request: Request,
    chunk_index: int = Query(..., ge=0, description="从 0 开始的分片序号"),
    chunk_offset: int = Query(..., ge=0, description="分片在文件中的起始字节"),
    chunk_size: int = Query(..., gt=0, description="当前分片字节数"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """顺序接收文件分片；只有服务端完整落盘后才确认该分片。"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.UPLOADING:
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}")
    _check_task_ownership(task, user)

    if task.use_oss:
        raise HTTPException(409, "请使用 OSS 上传接口")
    configured_chunk_size = settings.storage.upload_chunk_size_mb * 1024 * 1024
    total_size = int(task.file_size or 0)
    expected_offset = chunk_index * configured_chunk_size
    expected_size = min(configured_chunk_size, max(0, total_size - expected_offset))
    if chunk_offset != expected_offset or chunk_size != expected_size:
        raise HTTPException(status_code=400, detail="分片参数不正确，请重新上传")
    if chunk_size > configured_chunk_size or chunk_offset + chunk_size > total_size:
        raise HTTPException(status_code=400, detail="分片超出文件范围")

    # 重试请求可能在上一次传输结束前到达。每个请求独立接收，网络等待期间不持有行锁。
    attempt = Attempt(task_id, task.attempt_no)
    db.rollback()
    expected_end = chunk_offset + chunk_size
    async with anyio.wrap_file(await run_in_threadpool(TemporaryFile)) as incoming:
        received = 0
        last_progress = monotonic()
        async for data in request.stream():
            if not data:
                continue
            received += len(data)
            if received > chunk_size:
                raise HTTPException(status_code=400, detail="分片超出声明大小")
            await incoming.write(data)
            if monotonic() - last_progress > settings.storage.upload_stale_timeout_seconds / 3:
                if not await asyncio.to_thread(attempt.touch, TaskStatus.UPLOADING):
                    raise HTTPException(status_code=409, detail="上传已结束，请刷新任务列表")
                last_progress = monotonic()
        if received != chunk_size:
            raise HTTPException(status_code=400, detail="分片上传不完整")

        await run_in_threadpool(
            _append_chunk, db.get_bind(), attempt, incoming.wrapped, chunk_offset, expected_end,
        )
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
def complete_chunked_upload(
    background_tasks: BackgroundTasks,
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """校验已落盘文件大小，原子完成上传并启动转写。"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).with_for_update().first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    _check_task_ownership(task, user)

    if task.use_oss:
        raise HTTPException(409, "请使用 OSS 上传接口")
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

    number = finalize_upload(
        db, task, str(final_path), actual_size, partial_path if source_path == partial_path else None,
    )
    background_tasks.add_task(run_transcribe_task, task_id, number)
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
    if task.use_oss:
        raise HTTPException(409, "请使用 OSS 上传接口")
    logger.info(f"上传文件: task_id={task_id}, filename={task.original_filename}")

    task_upload_dir, _, file_path = _task_upload_paths(task)
    expected_size = task.file_size
    db.expunge(task)
    db.rollback()
    max_size = settings.storage.max_file_size_mb * 1024 * 1024

    attempt = Attempt(task_id, task.attempt_no)
    partial = task_upload_dir / f"{uuid4().hex}.part"
    try:
        await run_in_threadpool(task_upload_dir.mkdir, parents=True, exist_ok=True)
        actual_size = 0
        last_progress = monotonic()
        async with await anyio.open_file(partial, "xb") as f:
            async for chunk in request.stream():
                if not chunk:
                    continue
                actual_size += len(chunk)
                if actual_size > max_size:
                    raise HTTPException(status_code=400, detail="文件大小超过限制")
                await f.write(chunk)
                if monotonic() - last_progress > settings.storage.upload_stale_timeout_seconds / 3:
                    if not await asyncio.to_thread(attempt.touch, TaskStatus.UPLOADING):
                        raise HTTPException(status_code=409, detail="上传已结束，请刷新任务列表")
                    last_progress = monotonic()

        if actual_size != expected_size:
            raise HTTPException(
                status_code=400,
                detail=f"上传文件不完整，期望 {expected_size} 字节，实际 {actual_size} 字节，请重新上传",
            )

        # 上传完成，更新任务为 PENDING
        number = await run_in_threadpool(finalize_upload, db, task, str(file_path), actual_size, partial)
        logger.info(f"文件上传完成: task_id={task_id}, size={actual_size}")

        # 提交后台转写任务
        background_tasks.add_task(run_transcribe_task, task_id, number)

        return {
            "task_id": task_id,
            "status": "pending",
            "message": "文件上传成功，转写任务已创建",
        }

    except Exception as exc:
        db.rollback()
        message = exc.detail if isinstance(exc, HTTPException) else "上传失败，请稍后重试"
        attempt.fail(db, TaskStatus.UPLOADING, message)
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        logger.exception("Upload failed for task %s", task_id)
        raise BusinessException(message) from exc
    finally:
        await run_in_threadpool(partial.unlink, missing_ok=True)


async def _oss_call(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except oss_service.oss2.exceptions.OssError as exc:
        logger.warning("OSS %s 失败 (%s)", fn.__name__, type(exc).__name__)
        raise HTTPException(502, "OSS 请求失败，请检查网络和分片权限后重试") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


def _multipart_task(db, task_id, user, *, finishing=False):
    task = db.query(TranscribeTask).filter_by(task_id=task_id).first()
    if not task or task.user_no != user.user_no:
        raise HTTPException(404, "上传任务不存在")
    if not (task.use_oss and task.oss_key and task.oss_upload_id and task.oss_part_size):
        raise HTTPException(409, "该任务不支持分片续传")
    if task.status != TaskStatus.UPLOADING and not (finishing and task.status in {
        TaskStatus.PENDING, TaskStatus.QUEUED, TaskStatus.PROCESSING, TaskStatus.COMPLETED
    }):
        raise HTTPException(409, "上传已结束，请刷新任务列表")
    db.expunge(task)
    db.close()
    return task


@router.post("/upload/{task_id}/oss/urls")
def sign_oss_parts(task_id: str, first: int = Query(..., ge=1),
                   user: SysUser = Depends(get_current_user_dep), db: Session = Depends(get_db)):
    task = _multipart_task(db, task_id, user)
    count = (task.file_size + task.oss_part_size - 1) // task.oss_part_size
    if first > count:
        raise HTTPException(400, "分片编号超出范围")
    if not oss_service.budget_allows():
        return {"local_fallback": True}
    return {"urls": oss_service.sign_parts(task.oss_key, task.oss_upload_id, first, min(count, first+15))}


@router.post("/upload/{task_id}/oss/resume")
async def resume_oss(task_id: str, user: SysUser = Depends(get_current_user_dep), db: Session = Depends(get_db)):
    task = _multipart_task(db, task_id, user)
    if not await asyncio.to_thread(oss_service.budget_allows):
        return {"local_fallback": True}
    parts = await _oss_call(oss_service.inspect_parts, task.oss_key, task.oss_upload_id,
                            task.oss_part_size, task.file_size)
    return {"part_size": task.oss_part_size, "parts": parts, "assembled": parts is None,
            "chunk_max_retries": settings.storage.upload_chunk_max_retries}


@router.post("/upload/{task_id}/oss/complete")
async def complete_oss(task_id: str, background_tasks: BackgroundTasks,
                       user: SysUser = Depends(get_current_user_dep), db: Session = Depends(get_db)):
    task = _multipart_task(db, task_id, user, finishing=True)
    if task.status != TaskStatus.UPLOADING:
        return {"task_id": task_id, "status": task.status.value}
    if not await asyncio.to_thread(oss_service.budget_allows):
        return {"local_fallback": True}
    await _oss_call(oss_service.inspect_parts, task.oss_key, task.oss_upload_id,
                    task.oss_part_size, task.file_size, complete=True)
    try:
        number = finalize_upload(db, task, task.file_path, task.file_size)
    except HTTPException:
        current = db.query(TranscribeTask).filter_by(task_id=task_id).first()
        if not current or current.status == TaskStatus.FAILED:
            db.close()
            await asyncio.to_thread(cleanup_oss_file, task_id, task.oss_key)
            raise
        return {"task_id": task_id, "status": current.status.value}
    background_tasks.add_task(run_transcribe_task, task_id, number)
    return {"task_id": task_id, "status": "pending"}


@router.post("/upload/{task_id}/oss/local")
def switch_to_local(task_id: str, user: SysUser = Depends(get_current_user_dep), db: Session = Depends(get_db)):
    """Reuse the same task and quota when an in-progress cloud transfer is stopped."""
    task = db.query(TranscribeTask).filter_by(task_id=task_id, user_no=user.user_no).with_for_update().first()
    if not task or task.status != TaskStatus.UPLOADING:
        raise HTTPException(409, "任务已结束，请刷新列表")
    key, upload_id = task.oss_key, task.oss_upload_id
    if task.use_oss:
        task.use_oss = False
        task.oss_upload_id = task.oss_part_size = task.oss_key = None
        task.upload_received_bytes = 0
        task.updated_at = datetime.now()
        db.commit()
        if key:
            oss_service.abort_parts(key, upload_id)
            cleanup_oss_file(task_id, key)
    return {"chunk_size": settings.storage.upload_chunk_size_mb * 1024**2,
            "chunk_max_retries": settings.storage.upload_chunk_max_retries}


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
    if task.oss_upload_id:
        raise HTTPException(409, "请先合并分片")
    if task.oss_key != oss_key:
        logger.warning(f"OSS key mismatch for task {task_id}: expected={task.oss_key}, got={oss_key}")
        raise HTTPException(status_code=400, detail="oss_key 不匹配")

    db.close()
    if not await asyncio.to_thread(oss_service.budget_allows):
        return {"local_fallback": True}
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
    number = finalize_upload(db, task, task.file_path, oss_size)

    # 提交后台转写任务
    background_tasks.add_task(run_transcribe_task, task_id, number)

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
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).with_for_update().first()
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
    status, oss_key = task.status, task.oss_key
    attempt = Attempt(task_id, task.attempt_no)
    if not attempt.fail(db, status, reason):
        db.rollback()
        raise HTTPException(status_code=409, detail="任务状态已变更，请刷新任务列表")
    db.expunge(task)
    db.commit()
    if status == TaskStatus.UPLOADING:
        if task.oss_upload_id:
            await asyncio.to_thread(oss_service.abort_parts, oss_key, task.oss_upload_id)
        await run_in_threadpool(_cleanup_partial_upload, task)
    if oss_key:
        await asyncio.to_thread(cleanup_oss_file, task_id, oss_key)
    logger.info("Task cancelled: %s attempt=%s reason=%s", task_id, attempt.number, reason)

    return {
        "task_id": task_id,
        "status": "failed",
        "message": f"任务已取消（{reason}）",
    }


@router.post("/{task_id}/heartbeat", summary="任务心跳")
def task_heartbeat(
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
        _record_upload_progress(db, task, observed_bytes)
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
        number = reset_task_for_retry(db, task)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    background_tasks.add_task(run_transcribe_task, task_id, number)

    logger.info("Task retry submitted: %s attempt=%s", task_id, number)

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
            detail="暂不支持该视频网站，目前支持: Bilibili (bilibili.com, b23.tv)",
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
    background_tasks.add_task(run_transcribe_task, task.task_id, task.attempt_no)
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
    tasks = (
        query.order_by(TranscribeTask.created_at.desc(), TranscribeTask.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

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
def get_task(
    task_id: str,
    lib_id: Optional[int] = Query(None, description="文档库ID（从公共库访问时传入）"),
    user: Optional[SysUser] = Depends(get_optional_user_dep),
    db: Session = Depends(get_db),
    summary_only: bool = False,
):
    """详情页首次读取正文，重新生成期间仅轮询状态及优化文件版本。"""
    logger.info(f"获取任务详情: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    check_task_read_access(task, user, db, lib_id)

    # 在读取文件前取状态快照。若此时仍在发布结果，前端下一轮会再次确认版本。
    optimization_status = "processing" if task_id in _running_optimization_tasks else "idle"
    if summary_only:
        status, result_path = task.status, task.result_path
        db.close()
        updated_at = None
        if status == TaskStatus.COMPLETED and result_path and optimization_status == "idle":
            try:
                mtime = (Path(result_path) / "optimized.txt").stat().st_mtime
                updated_at = datetime.fromtimestamp(mtime).isoformat()
            except FileNotFoundError:
                pass  # 首次生成可能没有旧文件
        return {
            "task_id": task_id, "status": status.value,
            "optimization_status": optimization_status, "optimized_updated_at": updated_at,
        }

    result = task.to_dict()
    from app.models.note import TaskNote

    has_notes = db.query(TaskNote.id).filter(TaskNote.task_id == task_id).first() is not None

    # 已取得完整快照。在读取大文件和编码 JSON 之前归还连接。
    db.close()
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
    result["optimization_status"] = optimization_status

    return JSONResponse(result)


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


# 同一任务的导出和优化缓存失效串行，分散到固定数量的锁，避免按历史任务数增长。
_result_locks = tuple(threading.Lock() for _ in range(64))


def _result_lock(task_id: str):
    return _result_locks[hash(task_id) % len(_result_locks)]


def _ensure_docx(task: TranscribeTask, folder: Path, target: Path, kind: str):
    source = folder / ("transcript_formatted.txt" if kind == "txt" else "optimized.txt")
    tmp = folder / f"{uuid4().hex}.tmp"
    try:
        if kind == "txt" and not source.exists() and (folder / "transcript.txt").exists():
            utterances = folder / "utterances.json"
            formatted = format_transcript(
                (folder / "transcript.txt").read_text(encoding="utf-8"),
                json.loads(utterances.read_text(encoding="utf-8")) if utterances.exists() else [],
            )
            tmp.write_text(formatted, encoding="utf-8")
            tmp.replace(source)
        if not source.exists() or (target.exists() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns):
            return
        title = task.smart_title or Path(task.original_filename).stem
        _generate_docx(source.read_text(encoding="utf-8"), str(tmp), title=title)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


@router.get("/{task_id}/download/{format}", summary="下载转写结果")
def download_result(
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

    db.close()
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

    if format in ("txt", "optimized"):
        with _result_lock(task_id):
            _ensure_docx(task, result_dir, file_path, format)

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


def _publish_optimization(task_id: str, folder: Path, transcript: str, optimized: str):
    from app.database import SessionLocal

    formatted = folder / "transcript_formatted.txt"
    if formatted.exists():
        body = formatted.read_text(encoding="utf-8")
    else:
        timeline = folder / "utterances.json"
        body = format_transcript(transcript, json.loads(timeline.read_text(encoding="utf-8")) if timeline.exists() else [])
    markdown = f"# 转写结果\n\n## 原始转写\n\n{body}\n\n## 优化后文本\n\n{optimized}\n"
    suffix = uuid4().hex
    text_tmp, md_tmp = folder / f"{suffix}.txt.tmp", folder / f"{suffix}.md.tmp"
    try:
        text_tmp.write_text(optimized, encoding="utf-8")
        md_tmp.write_text(markdown, encoding="utf-8")
        with _result_lock(task_id), SessionLocal.begin() as db:
            enqueue_search(db, "task", task_id)
            text_tmp.replace(folder / "optimized.txt")
            md_tmp.replace(folder / "transcript.md")
            try:
                (folder / "optimized.docx").unlink(missing_ok=True)
            except OSError:
                # Windows 上下载可能仍占用旧文件。下次导出也会比对正文修改时间。
                logger.warning("[%s] 优化文档缓存正在使用", task_id, exc_info=True)
    finally:
        text_tmp.unlink(missing_ok=True)
        md_tmp.unlink(missing_ok=True)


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
    db.close()
    if not await run_in_threadpool(transcript_file.exists):
        raise HTTPException(status_code=400, detail="原始转写文本不存在，无法重试")

    if task_id in _running_optimization_tasks:
        raise HTTPException(status_code=409, detail="优化文本正在重新生成，请勿重复提交")

    optimized_file = result_dir / "optimized.txt"
    _running_optimization_tasks.add(task_id)

    async def _do_optimize():
        from app.services.llm_service import LLMTextService

        try:
            transcript = await run_in_threadpool(transcript_file.read_text, encoding="utf-8")
            if not transcript.strip():
                logger.warning(f"[{task_id}] Transcript is empty, skip optimization")
                return

            logger.info(f"[{task_id}] Retrying text optimization, transcript_len={len(transcript)}...")
            llm_service = LLMTextService()

            optimized_text = await llm_service.optimize_text(transcript)

            if optimized_text and optimized_text.strip():
                await run_in_threadpool(_publish_optimization, task_id, result_dir, transcript, optimized_text)
                logger.info(f"[{task_id}] Text optimization retry succeeded, saved to {optimized_file}")
            else:
                logger.warning(f"[{task_id}] Text optimization returned empty result")
        except Exception as e:
            logger.error(f"[{task_id}] Text optimization retry failed: {type(e).__name__}: {e}", exc_info=True)
        finally:
            _running_optimization_tasks.discard(task_id)

    background_tasks.add_task(_do_optimize)

    return {
        "task_id": task_id,
        "optimization_status": "processing",
        "message": "优化文本重新生成中，请稍后刷新页面查看",
    }


def _publish_title(attempt: Attempt, title: str):
    from app.database import SessionLocal
    from app.models.document import DocItem, TitleType

    with SessionLocal.begin() as db:
        task = attempt.rows(db, TaskStatus.COMPLETED).with_for_update().one_or_none()
        if task is None or (task.smart_title or "").strip():
            return
        task.smart_title = title
        db.query(DocItem).filter_by(task_id=attempt.task_id, title_type=TitleType.SMART).update(
            {"title": title}, synchronize_session=False,
        )
        enqueue_search(db, "task", attempt.task_id)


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
    db.close()
    if not await run_in_threadpool(transcript_file.exists):
        raise HTTPException(status_code=400, detail="原始转写文本不存在，无法重试")

    attempt = Attempt(task_id, task.attempt_no)

    async def _do_generate_title():
        from app.services.llm_service import LLMTextService

        try:
            transcript = await run_in_threadpool(transcript_file.read_text, encoding="utf-8")
            if not transcript.strip():
                logger.warning(f"[{task_id}] Transcript is empty, skip smart title generation")
                return

            logger.info(f"[{task_id}] Retrying smart title generation, transcript_len={len(transcript)}...")
            llm_service = LLMTextService()
            smart_title = await llm_service.generate_title(transcript)

            if smart_title and smart_title.strip():
                await run_in_threadpool(_publish_title, attempt, smart_title)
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
    return await run_in_threadpool(_delete_task, task_id, user, db)


def _delete_task(task_id: str, user: SysUser, db: Session):
    logger.info(f"删除任务: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).with_for_update().first()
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
    covers = [Path(di.cover_path) for di in doc_items if di.cover_path]
    for di in doc_items:
        # 更新文档库的 doc_count
        lib = db.query(DocLibrary).filter(DocLibrary.id == di.library_id).first()
        if lib:
            lib.doc_count = max(0, (lib.doc_count or 1) - 1)
        db.delete(di)

    release_quota(db, task.task_id, task.attempt_no)
    db.delete(task)
    enqueue_search(db, "task", task_id)
    db.commit()

    # 数据库提交成功后才删除文件，保留已结算的计费流水。
    if task.status == TaskStatus.UPLOADING:
        if task.oss_upload_id:
            oss_service.abort_parts(task.oss_key, task.oss_upload_id)
        _cleanup_partial_upload(task)
    if task.oss_key and "_uploading" in task.file_path:
        cleanup_oss_file(task_id, task.oss_key)
    _remove_task_files(task, covers)
    logger.info(f"任务已删除: task_id={task_id}")

    return {"message": f"任务 {task_id} 已删除"}


def _remove_task_files(task: TranscribeTask, covers: list[Path]) -> None:
    files = covers + [Path(p) for p in (task.file_path, task.audio_path) if p]
    if task.audio_path:
        # 仅处理明确归属本任务的旧版切片，绝不扫描或清空共享音频目录。
        parent = Path(task.audio_path).parent.resolve()
        chunks = parent / "chunks"
        if (parent.name == task.task_id and parent.is_relative_to(settings.storage.audio_dir.resolve())
                and chunks.is_dir() and chunks.resolve().parent == parent):
            files.extend(p for p in chunks.glob("chunk_*.wav") if re.fullmatch(r"chunk_\d+\.wav", p.name))
    for path in files:
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            logger.warning("[%s] 文件清理失败 %s", task.task_id, path, exc_info=True)
    if task.result_path:
        result = Path(task.result_path).resolve()
        owned = result.name == task.task_id or (
            result.parent.name == task.task_id and result.name == f"attempt-{task.attempt_no}"
        )
        if owned and result.is_dir() and settings.storage.result_dir.resolve() in result.parents:
            shutil.rmtree(result, ignore_errors=True)
