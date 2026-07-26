"""转写任务 API 路由"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File, Query
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.models.user import SysUser, UserType
from app.routers.auth_router import get_current_user_dep
from app.services.task_service import (
    create_task, run_transcribe_task, init_upload_task,
    finalize_upload, finalize_oss_upload, fail_upload_task,
    reset_task_for_retry, check_guest_daily_limit, _generate_docx,
)
from app.services.rate_limit_service import check_rate_limit
from app.services.quota_service import check_and_raise_if_quota_exceeded
from app.services.anomaly_service import check_rapid_tasks, detect_and_alert
from app.services.video_extractor_service import is_supported_url
from app.services import oss_service
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["转写任务"])


def _check_task_ownership(task: TranscribeTask, user: SysUser) -> None:
    """检查任务归属权限，非所有者且非管理员则拒绝"""
    if task.user_no != user.user_no and user.user_type not in (UserType.ADMIN, UserType.TOP):
        raise HTTPException(status_code=403, detail="无权访问该任务")


def _check_task_in_shared_library(task: TranscribeTask, db: Session) -> bool:
    """检查任务是否在公开且审核通过的文档库中（共享库中的任务允许其他用户只读访问）"""
    from app.models.document import DocItem, DocLibrary, ReviewStatus

    items = db.query(DocItem).filter(DocItem.task_id == task.task_id).all()
    if not items:
        return False

    lib_ids = list({i.library_id for i in items})
    approved = db.query(DocLibrary).filter(
        DocLibrary.id.in_(lib_ids),
        DocLibrary.is_public == True,
        DocLibrary.review_status == ReviewStatus.APPROVED,
        DocLibrary.is_deleted == False,
    ).first()
    return approved is not None


def _check_lib_public_access(db: Session, lib_id: int) -> bool:
    """检查指定文档库是否为公开且审核通过的（允许非归属人只读访问）"""
    from app.models.document import DocLibrary, ReviewStatus
    lib = db.query(DocLibrary).filter(
        DocLibrary.id == lib_id,
        DocLibrary.is_public == True,
        DocLibrary.review_status == ReviewStatus.APPROVED,
        DocLibrary.is_deleted == False,
    ).first()
    return lib is not None


def _enforce_task_limits(db: Session, user: SysUser, asr_model: str = "doubao_v2") -> None:
    """任务提交前统一检查：速率限制 + 异常检测 + 游客限制 + 配额"""
    check_rate_limit(db, user.user_no)

    rapid_count = check_rapid_tasks(db, user.user_no)
    if rapid_count >= settings.anomaly_detection.rapid_task_threshold:
        detect_and_alert(db, user.user_no, "rapid_task", {
            "count": rapid_count,
            "window_seconds": settings.anomaly_detection.rapid_task_window_seconds,
        })
        raise BusinessException("操作过于频繁，请稍后再试", 429)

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
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    初始化上传任务：创建 UPLOADING 状态的任务记录

    前端先调用此接口获取 task_id，再通过 /upload/{task_id}/file 上传文件内容。
    任务立即出现在列表中，状态为"上传中"。
    """
    logger.info(f"初始化上传: {filename}, size={file_size}, asr_model={asr_model}")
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

    # 判断是否使用 OSS 直传模式
    if settings.oss.is_configured:
        logger.info(f"OSS direct upload init: filename={filename}, size={file_size}, bucket={settings.oss.bucket_name}")
        # 先创建任务（不传 oss_key），让它生成 task_id
        task = init_upload_task(
            db=db,
            original_filename=filename,
            file_size=file_size,
            task_type=TaskType.UPLOAD,
            user_no=user.user_no,
            asr_model=asr_model,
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
    )

    logger.info(f"上传任务创建完成: task_id={task.task_id}")
    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "上传任务已初始化，请开始上传文件",
    }


@router.post("/upload/{task_id}/file", summary="上传文件内容（第二步）")
async def upload_file_content(
    background_tasks: BackgroundTasks,
    task_id: str,
    file: UploadFile = File(...),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    上传文件内容：接收文件并保存，完成后自动开始转写

    前端通过 XMLHttpRequest 上传以获取进度回调。
    上传成功后任务状态从 UPLOADING → PENDING → PROCESSING。
    上传失败后任务状态变为 FAILED，并记录失败原因。
    """
    logger.info(f"上传文件: task_id={task_id}, filename={file.filename}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    if task.status != TaskStatus.UPLOADING:
        raise HTTPException(status_code=400, detail=f"任务状态不正确，当前状态: {task.status.value}，期望: uploading")
    _check_task_ownership(task, user)

    settings.storage.ensure_dirs()
    safe_filename = f"{task_id}_{task.original_filename}"
    file_path = settings.storage.dated_upload_dir / safe_filename
    file_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        # 流式写入文件，避免大文件占用过多内存
        with open(file_path, "wb") as f:
            while True:
                chunk = await file.read(65536)  # 64KB chunks
                if not chunk:
                    break
                f.write(chunk)

        actual_size = file_path.stat().st_size

        # 校验实际文件大小
        max_size = settings.storage.max_file_size_mb * 1024 * 1024
        if actual_size > max_size:
            file_path.unlink(missing_ok=True)
            fail_upload_task(db, task_id, f"文件大小 {actual_size / 1024 / 1024:.1f}MB 超过限制")
            raise HTTPException(status_code=400, detail=f"文件大小超过限制")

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

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload failed for task {task_id}: {type(e).__name__}: {e}", exc_info=True)
        if file_path.exists():
            file_path.unlink(missing_ok=True)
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
    取消进行中的任务：将 UPLOADING/PENDING/PROCESSING 状态的任务标记为 FAILED

    - 上传中 (uploading): 取消上传
    - 等待中 (pending): 取消排队
    - 转写中 (processing): 取消转写（后台任务会检测到并停止）
    """
    logger.info(f"取消任务: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    cancellable_statuses = {TaskStatus.UPLOADING, TaskStatus.PENDING, TaskStatus.PROCESSING}
    if task.status not in cancellable_statuses:
        raise HTTPException(status_code=400, detail=f"只能取消进行中的任务，当前状态: {task.status.value}")
    _check_task_ownership(task, user)

    # 根据当前状态生成不同的取消原因
    cancel_reasons = {
        TaskStatus.UPLOADING: "用户取消上传",
        TaskStatus.PENDING: "用户取消任务",
        TaskStatus.PROCESSING: "用户取消转写",
    }
    reason = cancel_reasons.get(task.status, "用户取消任务")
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
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """进行中的任务定期发送心跳，后端检测超时未收到心跳的任务自动标记为失败"""
    logger.debug(f"心跳更新: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    # 只有进行中的任务才需要心跳
    active_statuses = {TaskStatus.UPLOADING, TaskStatus.PENDING, TaskStatus.PROCESSING}
    if task.status not in active_statuses:
        return {"task_id": task_id, "status": task.status.value, "message": "非进行中任务，忽略心跳"}
    _check_task_ownership(task, user)

    # 更新 updated_at 作为最后心跳时间
    task.updated_at = datetime.now()
    db.commit()
    return {"task_id": task_id, "status": task.status.value, "message": "心跳已更新"}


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
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取指定任务的详细信息"""
    logger.info(f"获取任务详情: task_id={task_id}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    # 权限：所有者/管理员可访问，或在公开共享库中也可访问
    if lib_id and _check_lib_public_access(db, lib_id):
        pass  # 通过公共库链接访问，放行
    elif _check_task_in_shared_library(task, db):
        pass  # 任务关联了公共库，放行
    else:
        _check_task_ownership(task, user)

    result = task.to_dict()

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

        # 读取带时间戳数据
        json_file = result_dir / "utterances.json"
        if json_file.exists():
            import json
            result["utterances"] = json.loads(json_file.read_text(encoding="utf-8"))

    return result


@router.get("/{task_id}/download/{format}", summary="下载转写结果")
async def download_result(
    task_id: str,
    format: str,
    lib_id: Optional[int] = Query(None, description="文档库ID（从公共库访问时传入）"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    下载转写结果文件

    - format: txt (= docx) / optimized (= docx) / srt / md / json
    """
    logger.info(f"下载结果: task_id={task_id}, format={format}")
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    # 权限：所有者/管理员可访问，或在公开共享库中也可访问
    if lib_id and _check_lib_public_access(db, lib_id):
        pass
    elif _check_task_in_shared_library(task, db):
        pass
    else:
        _check_task_ownership(task, user)

    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="任务未完成，无法下载")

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

    # 兼容旧任务：如果没有 docx 但有 txt，现场转换并存储
    if not file_path.exists() and format in ("txt", "optimized"):
        txt_name = "transcript.txt" if format == "txt" else "optimized.txt"
        legacy_txt = result_dir / txt_name
        if legacy_txt.exists():
            title = task.smart_title or Path(task.original_filename).stem
            _generate_docx(legacy_txt.read_text(encoding="utf-8"), str(file_path), title=title)
            logger.info(f"Migrated legacy {txt_name} to {filename} for task {task_id}")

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
    重试生成优化文本：当优化文本为空时，重新调用 LLM 生成优化文本

    - 仅支持 status=COMPLETED 的任务
    - 需要有原始转写文本（transcript.txt）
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

    optimized_file = result_dir / "optimized.txt"
    if optimized_file.exists():
        content = optimized_file.read_text(encoding="utf-8").strip()
        if content:
            raise HTTPException(status_code=400, detail="优化文本已存在，无需重试")

    async def _do_optimize():
        from app.services.llm_service import LLMTextService

        try:
            transcript = transcript_file.read_text(encoding="utf-8")
            if not transcript.strip():
                logger.warning(f"[{task_id}] Transcript is empty, skip optimization")
                return

            logger.info(f"[{task_id}] Retrying text optimization, transcript_len={len(transcript)}...")
            llm_service = LLMTextService()
            optimized_text = await llm_service.optimize_text(transcript)

            if optimized_text and optimized_text.strip():
                opt_path = result_dir / "optimized.txt"
                opt_path.write_text(optimized_text, encoding="utf-8")

                # 更新 Markdown 文件
                md_path = result_dir / "transcript.md"
                if md_path.exists():
                    md_content = md_path.read_text(encoding="utf-8")
                    if "## 优化后文本" not in md_content:
                        md_content += f"\n## 优化后文本\n\n{optimized_text}\n"
                        md_path.write_text(md_content, encoding="utf-8")

                logger.info(f"[{task_id}] Text optimization retry succeeded, saved to {opt_path}")
            else:
                logger.warning(f"[{task_id}] Text optimization returned empty result")
        except Exception as e:
            logger.error(f"[{task_id}] Text optimization retry failed: {type(e).__name__}: {e}", exc_info=True)

    background_tasks.add_task(_do_optimize)

    return {
        "task_id": task_id,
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
                        update_db.commit()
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
    doc_items = db.query(DocItem).filter(DocItem.task_id == task_id).all()
    for di in doc_items:
        # 清理 Meilisearch 索引 + 封面文件
        from app.services.document_service import _sync_meili
        _sync_meili(di, "delete")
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
    logger.info(f"任务已删除: task_id={task_id}")

    return {"message": f"任务 {task_id} 已删除"}

