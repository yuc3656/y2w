"""转写任务 API 路由"""

import asyncio
import logging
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
from app.services.task_service import create_task, run_transcribe_task
from app.services.video_extractor_service import is_supported_url

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["转写任务"])


@router.post("/upload", summary="上传音视频文件并创建转写任务")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    上传音视频文件，创建转写任务

    - 支持 mp4/avi/mkv/mov/mp3/wav/flac/m4a 格式
    - 文件大小不超过配置的限制（默认 500MB）
    """
    # 校验文件格式
    ext = Path(file.filename).suffix.lower()
    if ext not in settings.supported_formats.all_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}，支持: {settings.supported_formats.all_extensions}",
        )

    # 读取文件内容
    content = await file.read()
    file_size = len(content)

    # 校验文件大小
    max_size = settings.storage.max_file_size_mb * 1024 * 1024
    if file_size > max_size:
        raise HTTPException(
            status_code=400,
            detail=f"文件大小 {file_size / 1024 / 1024:.1f}MB 超过限制 {settings.storage.max_file_size_mb}MB",
        )

    # 保存上传文件
    settings.storage.ensure_dirs()
    task_id_prefix = f"{int(asyncio.get_event_loop().time() * 1000)}"
    safe_filename = f"{task_id_prefix}_{file.filename}"
    file_path = settings.storage.upload_dir / safe_filename
    file_path.write_bytes(content)

    # 创建任务记录
    task = create_task(
        db=db,
        original_filename=file.filename,
        file_path=str(file_path),
        file_size=file_size,
        task_type=TaskType.UPLOAD,
        user_no=user.user_no,
    )

    # 提交后台任务处理
    background_tasks.add_task(run_transcribe_task, task.task_id)

    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "文件上传成功，转写任务已创建",
    }


@router.post("/url", summary="通过视频网址创建转写任务")
async def submit_url(
    background_tasks: BackgroundTasks,
    url: str = Query(..., description="视频网页地址，如 Bilibili 视频链接"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    通过视频网页地址创建转写任务

    - 支持 Bilibili 等视频网站
    - 系统自动提取视频并转写
    """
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
    )

    # 提交后台任务处理
    background_tasks.add_task(run_transcribe_task, task.task_id)

    return {
        "task_id": task.task_id,
        "status": task.status.value,
        "message": "视频提取任务已创建，正在提取中",
    }


@router.get("/list", summary="获取转写任务列表")
async def list_tasks(
    status: Optional[str] = Query(None, description="按状态筛选: pending/processing/completed/failed"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取转写任务列表，支持分页和状态筛选"""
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

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [task.to_dict() for task in tasks],
    }


@router.get("/{task_id}", summary="获取转写任务详情")
async def get_task(
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """获取指定任务的详细信息"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    # 权限检查：普通用户只能查看自己的任务
    if user.user_type not in (UserType.ADMIN, UserType.TOP) and task.user_no != user.user_no:
        raise HTTPException(status_code=403, detail="无权访问该任务")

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
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """
    下载转写结果文件

    - format: txt / srt / md / json
    """
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    # 权限检查
    if user.user_type not in (UserType.ADMIN, UserType.TOP) and task.user_no != user.user_no:
        raise HTTPException(status_code=403, detail="无权访问该任务")

    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="任务未完成，无法下载")

    result_dir = Path(task.result_path)

    format_map = {
        "txt": ("transcript.txt", "text/plain"),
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

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {filename}")

    download_name = f"{Path(task.original_filename).stem}_{filename}"
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=download_name,
    )


@router.delete("/{task_id}", summary="删除转写任务")
async def delete_task(
    task_id: str,
    user: SysUser = Depends(get_current_user_dep),
    db: Session = Depends(get_db),
):
    """删除转写任务及其文件"""
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")

    # 权限检查：普通用户只能删除自己的任务，管理员可删除所有任务
    if user.user_type not in (UserType.ADMIN, UserType.TOP) and task.user_no != user.user_no:
        raise HTTPException(status_code=403, detail="无权删除该任务")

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

    return {"message": f"任务 {task_id} 已删除"}

