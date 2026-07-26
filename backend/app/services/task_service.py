"""转写任务处理器 - 核心业务流程

处理流程：
1. 接收上传文件 → 2. 视频提取音频 → 3. ASR 转写 → 4. LLM 文本优化 → 5. 保存结果
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from docx import Document


from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.models.user import SysUser, UserType
from app.exceptions import BusinessException
from app.services.audio_service import (
    extract_audio, is_video_file, get_media_duration,
    split_audio, CHUNK_DURATION,
)
from app.services.asr_service import get_asr_service
from app.services.llm_service import LLMTextService
from app.services.video_extractor_service import (
    extract_video_from_url, is_supported_url, extract_video_id,
)
from app.services.oss_service import download_to_local, delete_object
from app.services.quota_service import (
    check_user_quota_for_duration, consume_quota,
)

logger = logging.getLogger(__name__)


def cleanup_oss_file(task_id: str, oss_key: str):
    """清理 OSS 文件（非关键操作，失败仅警告）"""
    try:
        delete_object(oss_key)
        logger.info(f"[{task_id}] OSS文件已清理: {oss_key}")
    except Exception as e:
        logger.warning(f"[{task_id}] OSS文件清理失败: {e}")


def generate_task_id() -> str:
    """生成任务唯一标识"""
    return f"y2w_{uuid.uuid4().hex[:16]}"


_INVALID_FILENAME_CHARS = str.maketrans({'<': '_', '>': '_', ':': '_', '"': '_',
                                        '/': '_', '\\': '_', '|': '_', '?': '_', '*': '_'})


def sanitize_filename(name: str) -> str:
    """替换 Windows 文件名中的非法字符"""
    return name.translate(_INVALID_FILENAME_CHARS)


def check_guest_daily_limit(db: Session, user_no: int, is_guest: bool = True, asr_model: str = "doubao_v2") -> None:
    """检查游客/未认证用户每日创建任务数量限制，超限抛出 HTTPException。
    y2w ASR 任务不计入次数限制，各模型独立计数。"""
    cfg = settings.guest_limits
    if not cfg.enabled:
        return
    # y2w ASR 不计入次数
    if asr_model == "sensevoice":
        return
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    count = db.query(TranscribeTask).filter(
        TranscribeTask.user_no == user_no,
        TranscribeTask.created_at >= today_start,
        TranscribeTask.status != TaskStatus.FAILED,
        TranscribeTask.asr_model != "sensevoice",
    ).count()
    if count >= cfg.daily_task_limit:
        if is_guest:
            detail = f"豆包ASR每天仅可转写{cfg.daily_task_limit}次，请注册正式账号后继续使用，或使用 y2w ASR（不限次数）"
        else:
            detail = f"豆包ASR每天仅可转写{cfg.daily_task_limit}次，请认证手机号解锁正式权益，或使用 y2w ASR（不限次数）"
        raise HTTPException(status_code=403, detail=detail)


def create_task(
    db: Session,
    original_filename: str,
    file_path: str,
    file_size: int,
    task_type: TaskType = TaskType.UPLOAD,
    source_url: Optional[str] = None,
    user_no: Optional[int] = None,
    status: TaskStatus = TaskStatus.PENDING,
    oss_key: Optional[str] = None,
    asr_model: str = "doubao_v2",
) -> TranscribeTask:
    """
    创建转写任务记录

    Args:
        db: 数据库会话
        original_filename: 原始文件名
        file_path: 文件存储路径
        file_size: 文件大小
        task_type: 任务类型（upload/url）
        source_url: URL 来源地址（仅 url 类型任务）
        user_no: 用户编号
        status: 初始状态（默认 PENDING，上传流程使用 UPLOADING）
        oss_key: OSS 对象存储 key（OSS 直传模式使用）
        asr_model: ASR 模型（doubao_v2 / mimo_asr）

    Returns:
        TranscribeTask 任务记录
    """
    task = TranscribeTask(
        user_no=user_no,
        task_id=generate_task_id(),
        task_type=task_type,
        source_url=source_url,
        original_filename=original_filename,
        file_path=file_path,
        file_size=file_size,
        status=status,
        oss_key=oss_key,
        asr_model=asr_model,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    logger.info(f"Task created: {task.task_id}, type={task_type.value}, status={status.value}, asr={asr_model}, file={original_filename}")
    return task


def init_upload_task(
    db: Session,
    original_filename: str,
    file_size: int,
    task_type: TaskType = TaskType.UPLOAD,
    user_no: Optional[int] = None,
    oss_key: Optional[str] = None,
    asr_model: str = "doubao_v2",
) -> TranscribeTask:
    """
    初始化上传任务（状态为 UPLOADING，文件路径为占位符）

    上传完成后调用 finalize_upload 更新为 PENDING。
    上传失败时调用 fail_upload_task 标记为 FAILED。
    若提供 oss_key，表示使用 OSS 直传模式（文件上传到 OSS 而非本地）。
    """
    task_id = generate_task_id()
    placeholder_path = str(settings.storage.upload_dir / "_uploading" / task_id)
    return create_task(
        db=db,
        original_filename=original_filename,
        file_path=placeholder_path,
        file_size=file_size,
        task_type=task_type,
        user_no=user_no,
        status=TaskStatus.UPLOADING,
        oss_key=oss_key,
        asr_model=asr_model,
    )


def finalize_upload(db: Session, task_id: str, file_path: str, file_size: int) -> TranscribeTask:
    """
    上传完成：更新任务文件路径和状态为 PENDING

    Args:
        db: 数据库会话
        task_id: 任务唯一标识
        file_path: 实际文件存储路径
        file_size: 实际文件大小

    Returns:
        更新后的 TranscribeTask
    """
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        logger.error(f"Task not found for finalize: {task_id}")
        return None
    task.file_path = file_path
    task.file_size = file_size
    task.status = TaskStatus.PENDING
    db.commit()
    db.refresh(task)
    logger.info(f"Upload finalized: {task_id}, file_size={file_size}, status=PENDING")
    return task


def fail_upload_task(db: Session, task_id: str, error_message: str) -> TranscribeTask:
    """
    上传失败：标记任务为 FAILED 并记录错误原因

    Args:
        db: 数据库会话
        task_id: 任务唯一标识
        error_message: 失败原因描述

    Returns:
        更新后的 TranscribeTask
    """
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        logger.error(f"Task not found for fail: {task_id}")
        return None
    task.status = TaskStatus.FAILED
    task.error_message = error_message
    db.commit()
    db.refresh(task)
    logger.info(f"Upload failed: {task_id}, reason={error_message}")

    # 清理 OSS 文件（如果有）
    if task.oss_key:
        cleanup_oss_file(task_id, task.oss_key)

    return task


def reset_task_for_retry(db: Session, task_id: str) -> TranscribeTask:
    """
    重置 FAILED 任务以便重新提交到处理流水线

    - URL 任务：清除 file_path 以便从 source_url 重新下载
    - 上传任务：验证 file_path 上的文件仍然存在，不存在则报错
    - 清除中间产物字段，状态重置为 PENDING
    """
    import os as _os

    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        raise ValueError(f"任务不存在: {task_id}")
    if task.status != TaskStatus.FAILED:
        raise ValueError(f"只能重试失败的任务，当前状态: {task.status.value}")

    if task.task_type == TaskType.URL:
        if not task.source_url:
            raise ValueError("该任务缺少视频来源地址，无法重试")
        task.file_path = str(settings.storage.dated_upload_dir / task_id / f"retry_{task_id}")
        task.file_size = 0
    else:
        if not task.file_path or not _os.path.exists(task.file_path):
            raise ValueError("原始文件已不存在，请重新上传")

    task.audio_path = None
    task.result_path = None
    task.duration = None
    task.smart_title = None
    task.error_message = None
    task.status = TaskStatus.PENDING

    db.commit()
    db.refresh(task)
    logger.info(f"Task reset for retry: {task_id}, type={task.task_type.value}")
    return task


def finalize_oss_upload(db: Session, task_id: str) -> TranscribeTask:
    """
    OSS 直传完成：将任务状态从 UPLOADING 更新为 PENDING

    文件已在 OSS 中，后台流水线会在处理时从 OSS 下载到本地。
    """
    task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if not task:
        logger.error(f"Task not found for OSS finalize: {task_id}")
        return None
    task.status = TaskStatus.PENDING
    db.commit()
    db.refresh(task)
    logger.info(f"OSS upload finalized: {task_id}, oss_key={task.oss_key}, status=PENDING")
    return task


def save_result_files(task_id: str, text: str, utterances: list, optimized_text: str = None) -> str:
    """
    保存转写结果文件

    Args:
        task_id: 任务 ID
        text: 原始转写文本
        utterances: 带时间戳的逐句数据
        optimized_text: LLM 优化后的文本

    Returns:
        结果目录路径
    """
    result_dir = settings.storage.dated_result_dir / task_id
    result_dir.mkdir(parents=True, exist_ok=True)

    # 保存纯文本
    txt_path = result_dir / "transcript.txt"
    txt_path.write_text(text, encoding="utf-8")

    # 保存带时间戳的 JSON
    json_path = result_dir / "utterances.json"
    json_path.write_text(
        json.dumps(utterances, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 保存 SRT 字幕格式
    srt_path = result_dir / "transcript.srt"
    srt_content = _generate_srt(utterances)
    srt_path.write_text(srt_content, encoding="utf-8")

    # 保存 Markdown 格式
    md_path = result_dir / "transcript.md"
    md_content = f"# 转写结果\n\n## 原始转写\n\n{text}\n"
    if optimized_text:
        md_content += f"\n## 优化后文本\n\n{optimized_text}\n"
    md_path.write_text(md_content, encoding="utf-8")

    # 保存优化后的文本
    if optimized_text:
        opt_path = result_dir / "optimized.txt"
        opt_path.write_text(optimized_text, encoding="utf-8")

    logger.info(f"Result files saved to {result_dir}")
    return str(result_dir)


def _generate_srt(utterances: list) -> str:
    """
    生成 SRT 字幕格式内容

    Args:
        utterances: 带时间戳的逐句数据

    Returns:
        SRT 格式字符串
    """
    if not utterances:
        # 降级处理：无时间戳时生成单条提示
        return "1\n00:00:00,000 --> 00:00:10,000\n[该 ASR 模型不支持时间戳，请查看 transcript.txt 获取完整文本]\n"

    lines = []
    for i, utt in enumerate(utterances, 1):
        start_ms = utt.get("start_time", 0)
        end_ms = utt.get("end_time", 0)
        start_str = _ms_to_srt_time(start_ms)
        end_str = _ms_to_srt_time(end_ms)
        lines.append(f"{i}")
        lines.append(f"{start_str} --> {end_str}")
        lines.append(utt.get("text", ""))
        lines.append("")
    return "\n".join(lines)


def _ms_to_srt_time(ms: int) -> str:
    """毫秒转 SRT 时间格式 HH:MM:SS,mmm"""
    hours = ms // 3600000
    minutes = (ms % 3600000) // 60000
    seconds = (ms % 60000) // 1000
    milliseconds = ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"


def _generate_docx(text: str, output_path: str, title: str = "") -> None:
    """生成 DOCX 文件"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc = Document()

    # 设置中文字体，确保 WPS/Office 正确渲染中文
    cjk_font = "等线"
    for style_name in ("Normal", "Heading 1"):
        style = doc.styles[style_name]
        rPr = style.element.get_or_add_rPr()
        rFonts = rPr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = OxmlElement("w:rFonts")
            rPr.insert(0, rFonts)
        rFonts.set(qn("w:eastAsia"), cjk_font)

    if title:
        doc.add_heading(title, level=1)
    for paragraph in text.split("\n"):
        p = doc.add_paragraph()
        p.add_run(paragraph.strip() or " ")
    doc.save(output_path)


def run_transcribe_task(task_id: str):
    """同步入口，供 BackgroundTasks 调用，内部启动真正的异步任务"""
    import asyncio
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    async def _wrapper():
        await process_transcribe_task(task_id)

    if loop and loop.is_running():
        # 已在事件循环中，创建独立任务
        asyncio.ensure_future(_wrapper())
    else:
        # 没有事件循环（不应出现），直接跑
        asyncio.run(_wrapper())


async def process_transcribe_task(task_id: str):
    """
    异步处理转写任务（核心流程）

    Args:
        task_id: 任务 ID
    """
    from datetime import datetime

    db = SessionLocal()

    def _heartbeat():
        """更新任务心跳时间（在线程池中调用，避免阻塞事件循环）"""
        task.updated_at = datetime.now()
        db.commit()

    async def _async_heartbeat():
        """异步版本心跳，通过线程池执行 DB 操作"""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _heartbeat)

    async def _periodic_heartbeat(interval=10):
        """定期发送心跳，用于长时间运行的 LLM 调用期间"""
        while True:
            await asyncio.sleep(interval)
            await _async_heartbeat()

    try:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if not task:
            logger.error(f"Task not found: {task_id}")
            return

        # 检查任务是否已被取消
        if task.status == TaskStatus.FAILED:
            logger.info(f"[{task_id}] Task already cancelled/failed, skipping")
            return

        # 更新状态为处理中
        task.status = TaskStatus.PROCESSING
        db.commit()
        logger.info(f"[{task_id}] 开始处理, type={task.task_type.value}, asr_model={task.asr_model or 'doubao_v2'}")

        try:
            # Step 0: 如果是 URL 任务，先提取视频
            if task.task_type == TaskType.URL and task.source_url:
                # 取消检测 + 心跳
                db.refresh(task)
                await _async_heartbeat()
                if task.status == TaskStatus.FAILED:
                    logger.info(f"[{task_id}] Task cancelled before URL extraction")
                    return

                logger.info(f"[{task_id}] Extracting video from URL: {task.source_url}")
                video_id = extract_video_id(task.source_url) or task_id
                output_dir = str(settings.storage.dated_upload_dir / task_id)
                downloaded_path, video_title = await extract_video_from_url(
                    url=task.source_url,
                    output_dir=output_dir,
                    video_id=video_id,
                    prefer_audio=True,
                )
                task.file_path = downloaded_path
                task.original_filename = sanitize_filename(video_title or Path(downloaded_path).name)
                task.file_size = Path(downloaded_path).stat().st_size
                db.commit()
                logger.info(f"[{task_id}] Video extracted: {downloaded_path}")

            # Step 0.5: OSS 直传模式 —— 从 OSS 下载文件到本地
            if task.oss_key and "_uploading" in (task.file_path or ""):
                db.refresh(task)
                await _async_heartbeat()
                if task.status == TaskStatus.FAILED:
                    logger.info(f"[{task_id}] Task cancelled before OSS download")
                    return

                logger.info(f"[{task_id}] Downloading file from OSS: {task.oss_key}")
                file_ext = Path(task.original_filename).suffix
                local_path = str(
                    settings.storage.dated_upload_dir
                    / task_id
                    / f"{task_id}{file_ext}"
                )
                Path(local_path).parent.mkdir(parents=True, exist_ok=True)
                await asyncio.to_thread(download_to_local, task.oss_key, local_path)
                task.file_path = local_path
                task.file_size = Path(local_path).stat().st_size
                db.commit()
                logger.info(f"[{task_id}] OSS download complete: {local_path}")

                # 下载完成后清理 OSS 中的文件（非关键，失败仅警告）
                try:
                    await asyncio.to_thread(delete_object, task.oss_key)
                    logger.info(f"[{task_id}] OSS file deleted: {task.oss_key}")
                except Exception as e:
                    logger.warning(f"[{task_id}] Failed to delete OSS file (non-critical): {e}")

            # Step 1: 如果是视频文件，提取音频
            # 取消检测 + 心跳
            db.refresh(task)
            await _async_heartbeat()
            if task.status == TaskStatus.FAILED:
                logger.info(f"[{task_id}] Task cancelled before audio extraction")
                return

            file_path = task.file_path
            audio_filename = sanitize_filename(Path(task.original_filename).stem) + ".wav"
            audio_path = str(settings.storage.dated_audio_dir / task_id / audio_filename)
            Path(audio_path).parent.mkdir(parents=True, exist_ok=True)
            await extract_audio(file_path, audio_path)
            task.audio_path = audio_path
            db.commit()

            duration = await get_media_duration(task.audio_path)
            task.duration = duration
            db.commit()
            logger.info(f"[{task_id}] 音频提取完成, duration={duration:.0f}s")

            # 时长限制检查（游客 & 未绑定手机号的用户）
            # y2w ASR (sensevoice) 对游客不限制时长
            if settings.guest_limits.enabled and task.asr_model != "sensevoice":
                user = db.query(SysUser).filter(SysUser.user_no == task.user_no).first()
                is_guest = user and user.user_type == UserType.GUEST
                need_phone = user and user.user_type != UserType.TOP and not (user.phone and user.phone_verified)
                if is_guest or need_phone:
                    max_dur = settings.guest_limits.max_duration_seconds
                    if duration > max_dur:
                        max_min = max_dur // 60
                        if is_guest:
                            hint = f"{max_min}分钟，请注册正式账号解锁更长时长，或使用 y2w ASR（不限时长）"
                        else:
                            hint = f"{max_min}分钟，请认证手机号解锁正式权益，或使用 y2w ASR（不限时长）"
                        raise BusinessException(
                            f"当前时长{duration / 60:.1f}分钟，"
                            f"豆包ASR单次最大可处理{hint}"
                        )

            # 月度配额检查（所有非 TOP 用户）
            if task.user_no:
                check_user_quota_for_duration(db, task.user_no, duration, task.asr_model or "doubao_v2")

            # 取消检测：ASR 转写前 + 心跳
            db.refresh(task)
            await _async_heartbeat()
            if task.status == TaskStatus.FAILED:
                logger.info(f"[{task_id}] Task cancelled before ASR transcription")
                return

            # Step 2: ASR 语音识别
            logger.info(f"[{task_id}] Starting ASR transcription with model={task.asr_model}...")
            asr_service = get_asr_service(task.asr_model or "doubao_v2")

            if task.duration > CHUNK_DURATION:
                chunk_dir = str(Path(task.audio_path).parent / "chunks")
                logger.info(f"[{task_id}] 音频时长 {task.duration:.0f}s 超过 {CHUNK_DURATION}s，分段处理")
                chunk_paths = await split_audio(task.audio_path, chunk_dir, task.duration)
                asr_result = await asr_service.transcribe_chunks(chunk_paths, heartbeat_callback=_heartbeat)
            else:
                asr_result = await asr_service.transcribe_local_file(task.audio_path, heartbeat_callback=_heartbeat)

            logger.info(f"[{task_id}] ASR转写完成, text_len={len(asr_result.text)}, utterances={len(asr_result.utterances)}")

            # Step 2.5: SenseVoice 错字校正（仅本地 ASR）
            proofread_text = asr_result.text
            if task.asr_model == "sensevoice":
                try:
                    logger.info(f"[{task_id}] Proofreading SenseVoice transcription...")
                    await _async_heartbeat()
                    llm_service = LLMTextService()
                    # LLM 调用期间定期发心跳，防止被误判为超时
                    async def _proofread_with_heartbeat():
                        heartbeat_task = asyncio.create_task(_periodic_heartbeat())
                        try:
                            return await llm_service.proofread_text(asr_result.text)
                        finally:
                            heartbeat_task.cancel()
                    proofread_text = await _proofread_with_heartbeat()
                except Exception as e:
                    logger.warning(f"[{task_id}] Text proofread failed (non-critical), using original: {e}")
                    proofread_text = asr_result.text

            # Step 3: 生成智能标题（非关键步骤）
            try:
                logger.info(f"[{task_id}] Generating smart title...")
                await _async_heartbeat()
                llm_service = LLMTextService()
                smart_title = await llm_service.generate_title(proofread_text)
                if smart_title:
                    task.smart_title = smart_title
                    db.commit()
            except Exception as e:
                logger.warning(f"[{task_id}] Smart title generation failed (non-critical): {e}")

            # Step 4: LLM 文本优化（可选）
            optimized_text = None
            try:
                logger.info(f"[{task_id}] Starting text optimization...")
                await _async_heartbeat()
                llm_service = LLMTextService()
                async def _optimize_with_heartbeat():
                    heartbeat_task = asyncio.create_task(_periodic_heartbeat())
                    try:
                        return await llm_service.optimize_text(proofread_text)
                    finally:
                        heartbeat_task.cancel()
                optimized_text = await _optimize_with_heartbeat()
            except Exception as e:
                logger.warning(f"[{task_id}] Text optimization failed (non-critical): {e}")

            # 取消检测：保存结果前 + 心跳
            db.refresh(task)
            await _async_heartbeat()
            if task.status == TaskStatus.FAILED:
                logger.info(f"[{task_id}] Task cancelled before saving results")
                return

            # Step 5: 保存结果文件
            result_dir = save_result_files(
                task_id=task_id,
                text=asr_result.text,
                utterances=asr_result.utterances,
                optimized_text=optimized_text,
            )
            task.result_path = result_dir
            task.status = TaskStatus.COMPLETED
            db.commit()

            # 扣减配额（根据 ASR 模型倍率计算）
            if task.user_no and task.duration:
                try:
                    consume_quota(db, task.user_no, task.duration, task.asr_model or "doubao_v2")
                except Exception as e:
                    logger.error(f"[{task_id}] Failed to consume quota (non-critical): {e}")

            logger.info(f"[{task_id}] 任务处理完成, title={task.smart_title or '-'}, text_len={len(asr_result.text)}, duration={task.duration:.0f}s")

        except BusinessException as e:
            # 业务异常：消息可安全展示给用户
            logger.warning(f"[{task_id}] Business error: {e.message}")
            db.refresh(task)
            if task.status == TaskStatus.FAILED:
                logger.info(f"[{task_id}] Task already cancelled, not overwriting")
                return
            task.status = TaskStatus.FAILED
            task.error_message = e.message
            db.commit()
        except Exception as e:
            # 系统异常：日志记录完整堆栈，前端只给通用提示
            logger.error(f"[{task_id}] Task failed: {type(e).__name__}: {e}", exc_info=True)
            db.refresh(task)
            if task.status == TaskStatus.FAILED:
                logger.info(f"[{task_id}] Task already cancelled, not overwriting")
                return
            task.status = TaskStatus.FAILED
            task.error_message = "处理异常，请稍后重试"
            db.commit()

    except Exception as e:
        logger.error(f"[{task_id}] Unexpected error in task processing: {type(e).__name__}: {e}", exc_info=True)
    finally:
        db.close()
