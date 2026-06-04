"""转写任务处理器 - 核心业务流程

处理流程：
1. 接收上传文件 → 2. 视频提取音频 → 3. ASR 转写 → 4. LLM 文本优化 → 5. 保存结果
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.services.audio_service import extract_audio, is_video_file, get_media_duration
from app.services.asr_service import VolcengineASRService
from app.services.llm_service import LLMTextService
from app.services.video_extractor_service import (
    extract_video_from_url, is_supported_url, extract_video_id,
)

logger = logging.getLogger(__name__)


def generate_task_id() -> str:
    """生成任务唯一标识"""
    return f"y2w_{uuid.uuid4().hex[:16]}"


def create_task(
    db: Session,
    original_filename: str,
    file_path: str,
    file_size: int,
    task_type: TaskType = TaskType.UPLOAD,
    source_url: Optional[str] = None,
    user_no: Optional[int] = None,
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
        status=TaskStatus.PENDING,
        asr_model="doubao_v2",
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    logger.info(f"Task created: {task.task_id}, type={task_type.value}, file={original_filename}")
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
    result_dir = settings.storage.result_dir / task_id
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
    db = SessionLocal()
    try:
        task = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
        if not task:
            logger.error(f"Task not found: {task_id}")
            return

        # 更新状态为处理中
        task.status = TaskStatus.PROCESSING
        db.commit()

        try:
            # Step 0: 如果是 URL 任务，先提取视频
            if task.task_type == TaskType.URL and task.source_url:
                logger.info(f"[{task_id}] Extracting video from URL: {task.source_url}")
                video_id = extract_video_id(task.source_url) or task_id
                output_dir = str(settings.storage.upload_dir / task_id)
                downloaded_path = await extract_video_from_url(
                    url=task.source_url,
                    output_dir=output_dir,
                    video_id=video_id,
                    prefer_audio=False,  # 下载完整视频，后续再提取音频
                )
                # 更新文件路径和大小
                task.file_path = downloaded_path
                task.original_filename = Path(downloaded_path).name
                task.file_size = Path(downloaded_path).stat().st_size
                db.commit()
                logger.info(f"[{task_id}] Video extracted: {downloaded_path}")

            # Step 1: 如果是视频文件，提取音频
            file_path = task.file_path
            if is_video_file(file_path):
                audio_filename = Path(task.original_filename).stem + ".wav"
                audio_path = str(settings.storage.audio_dir / task_id / audio_filename)
                Path(audio_path).parent.mkdir(parents=True, exist_ok=True)

                logger.info(f"[{task_id}] Extracting audio from video...")
                await extract_audio(file_path, audio_path)
                task.audio_path = audio_path
                db.commit()
            else:
                # 音频文件直接使用，但需要转换为 wav 格式（如果需要）
                ext = Path(file_path).suffix.lower()
                if ext != ".wav":
                    audio_filename = Path(task.original_filename).stem + ".wav"
                    audio_path = str(settings.storage.audio_dir / task_id / audio_filename)
                    Path(audio_path).parent.mkdir(parents=True, exist_ok=True)
                    # 用 FFmpeg 转换格式
                    await extract_audio(file_path, audio_path)
                    task.audio_path = audio_path
                    db.commit()
                else:
                    task.audio_path = file_path
                    db.commit()

            # 获取时长
            duration = await get_media_duration(task.audio_path)
            task.duration = duration
            db.commit()

            # Step 2: ASR 语音识别
            logger.info(f"[{task_id}] Starting ASR transcription with model={task.asr_model}...")
            asr_service = VolcengineASRService()
            asr_result = await asr_service.transcribe_local_file(task.audio_path)

            # Step 3: 生成智能标题（非关键步骤）
            try:
                logger.info(f"[{task_id}] Generating smart title...")
                llm_service = LLMTextService()
                smart_title = await llm_service.generate_title(asr_result.text)
                if smart_title:
                    task.smart_title = smart_title
                    db.commit()
            except Exception as e:
                logger.warning(f"[{task_id}] Smart title generation failed (non-critical): {e}")

            # Step 4: LLM 文本优化（可选）
            optimized_text = None
            try:
                logger.info(f"[{task_id}] Starting text optimization...")
                llm_service = LLMTextService()
                optimized_text = await llm_service.optimize_text(asr_result.text)
            except Exception as e:
                logger.warning(f"[{task_id}] Text optimization failed (non-critical): {e}")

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

            logger.info(f"[{task_id}] Task completed successfully")

        except Exception as e:
            logger.error(f"[{task_id}] Task failed: {e}", exc_info=True)
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            db.commit()

    except Exception as e:
        logger.error(f"[{task_id}] Unexpected error in task processing: {e}", exc_info=True)
    finally:
        db.close()
