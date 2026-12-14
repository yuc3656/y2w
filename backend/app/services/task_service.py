"""转写任务处理器 - 核心业务流程

处理流程：
1. 接收上传文件 → 2. 视频提取音频 → 3. ASR 转写 → 4. LLM 文本优化 → 5. 保存结果
"""

import asyncio
import json
import logging
import re
import uuid
import shutil
from contextlib import suppress
from datetime import datetime
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Optional

from app.logging_context import request_id_var, user_no_var

from docx import Document


from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.models.task import TranscribeTask, TaskStatus, TaskType
from app.services.task_execution import Attempt, AttemptStopped
from app.exceptions import BusinessException, safe_error_hint
from app.services.audio_service import (
    extract_audio, get_media_duration,
    split_audio, CHUNK_DURATION,
)
from app.services.asr_service import get_asr_service
from app.services.llm_service import LLMTextService
from app.services.video_extractor_service import (
    extract_video_from_url, extract_video_id,
)
from app.services.oss_service import download_to_local, delete_object

logger = logging.getLogger(__name__)

# 并发控制信号量（懒初始化）。所有访问必须发生在 Uvicorn 主事件循环中。
_task_semaphore: Optional[asyncio.BoundedSemaphore] = None
_QUEUE_HEARTBEAT_INTERVAL_SECONDS = 10
_running_transcribe_tasks: set[asyncio.Task] = set()

# 原始转写排版参数：句间短停顿保留为换行，明显停顿或段落过长时插入空行。
_PARAGRAPH_PAUSE_MS = 1500
_MAX_SENTENCES_PER_PARAGRAPH = 6
_MAX_PARAGRAPH_CHARS = 180
_SENTENCE_PATTERN = re.compile(
    r".+?(?:(?:[。！？!?；;…]+|(?<!\d)\.(?!\d))[”’」』】）》）]*|$)"
)


def _get_task_semaphore() -> asyncio.BoundedSemaphore:
    """获取任务并发信号量（懒初始化，从配置读取最大并发数）"""
    global _task_semaphore
    if _task_semaphore is None:
        max_concurrent = settings.task.max_concurrent
        _task_semaphore = asyncio.BoundedSemaphore(max_concurrent)
        logger.info(f"任务并发信号量已初始化，最大并发数: {max_concurrent}")
    return _task_semaphore


async def _wait_for_task_slot(attempt: Attempt, semaphore: asyncio.BoundedSemaphore) -> bool:
    """等待并发槽位，并在等待期间维持心跳和检测用户取消。"""
    acquire_task = asyncio.create_task(semaphore.acquire())
    acquired_here = False
    try:
        while True:
            done, _ = await asyncio.wait(
                {acquire_task},
                timeout=_QUEUE_HEARTBEAT_INTERVAL_SECONDS,
            )
            if acquire_task in done:
                await acquire_task
                acquired_here = True
                return True

            should_continue = await asyncio.to_thread(attempt.touch, TaskStatus.QUEUED)
            if not should_continue:
                logger.info(f"[{attempt.task_id}] 排队期间任务已取消或状态已变化，停止等待")
                return False
    finally:
        if not acquire_task.done():
            acquire_task.cancel()
            try:
                await acquire_task
            except asyncio.CancelledError:
                pass
        elif not acquired_here and not acquire_task.cancelled():
            # 心跳检查和信号量放行可能同时发生。若此时决定停止等待，
            # acquire_task 已拿到的名额必须在本层归还，避免并发容量泄漏。
            await acquire_task
            semaphore.release()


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
    use_oss: bool = False,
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
        use_oss: 是否使用 OSS 直传加速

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
        use_oss=use_oss,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    logger.info(f"Task created: {task.task_id}, type={task_type.value}, status={status.value}, asr={asr_model}, use_oss={use_oss}, file={original_filename}")
    return task


def init_upload_task(
    db: Session,
    original_filename: str,
    file_size: int,
    task_type: TaskType = TaskType.UPLOAD,
    user_no: Optional[int] = None,
    oss_key: Optional[str] = None,
    asr_model: str = "doubao_v2",
    use_oss: bool = False,
) -> TranscribeTask:
    """
    初始化上传任务（状态为 UPLOADING，文件路径为占位符）

    上传完成后调用 finalize_upload 更新为 PENDING。
    上传失败时由 Attempt.fail 标记为 FAILED。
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
        use_oss=use_oss,
    )


def finalize_upload(
    db: Session, task: TranscribeTask, file_path: str, file_size: int, partial: Path | None = None,
) -> int:
    """本地上传和 OSS 共用，仅允许 UPLOADING 转入 PENDING。"""
    attempt = Attempt(task.task_id, task.attempt_no)
    if not attempt.update(db, TaskStatus.UPLOADING, status=TaskStatus.PENDING, file_path=file_path,
                          file_size=file_size, upload_received_bytes=file_size):
        db.rollback()
        raise HTTPException(status_code=409, detail="上传已结束，请刷新任务列表")
    if partial is not None:
        partial.replace(file_path)
    db.commit()
    return attempt.number


def reset_task_for_retry(db: Session, task: TranscribeTask) -> int:
    """按请求读取的旧轮次原子领取下一轮，返回必须传入调度器的轮次号。"""
    if task.status != TaskStatus.FAILED:
        raise ValueError(f"只能重试失败的任务，当前状态: {task.status.value}")
    attempt = Attempt(task.task_id, task.attempt_no)
    if task.task_type == TaskType.URL:
        if not task.source_url:
            raise ValueError("该任务缺少视频来源地址，无法重试")
    elif not task.file_path or not Path(task.file_path).is_file():
        raise ValueError("原始文件已不存在，请重新上传")

    number = attempt.number + 1
    if not attempt.update(
        db, TaskStatus.FAILED, status=TaskStatus.PENDING, attempt_no=number, alerted=False,
        audio_path=None, result_path=None, duration=None, smart_title=None, error_message=None,
    ):
        db.rollback()
        raise ValueError("任务已被重试或删除，请刷新任务列表")
    db.commit()
    logger.info("[%s] 重置任务，开始第 %s 轮", attempt.task_id, number)
    return number


def _split_sentences(text: str) -> list[str]:
    """无 ASR 分句数据时，按中英文句末标点进行保守分句。"""
    normalized = re.sub(r"\s+", " ", text or "").strip()
    if not normalized:
        return []

    sentences = [
        match.group(0).strip()
        for match in _SENTENCE_PATTERN.finditer(normalized)
        if match.group(0).strip()
    ]
    return sentences or [normalized]


def _format_sentence_groups(
    sentences: list[str],
    paragraph_breaks: set[int] | None = None,
) -> str:
    """每句一行，并按显式断点或长度上限形成自然段。"""
    paragraph_breaks = paragraph_breaks or set()
    lines: list[str] = []
    paragraph_sentence_count = 0
    paragraph_char_count = 0

    for index, sentence in enumerate(sentences):
        cleaned = sentence.strip()
        if not cleaned:
            continue

        lines.append(cleaned)
        paragraph_sentence_count += 1
        paragraph_char_count += len(cleaned)

        is_last = index == len(sentences) - 1
        should_break = (
            index in paragraph_breaks
            or paragraph_sentence_count >= _MAX_SENTENCES_PER_PARAGRAPH
            or paragraph_char_count >= _MAX_PARAGRAPH_CHARS
        )
        if not is_last and should_break:
            lines.append("")
            paragraph_sentence_count = 0
            paragraph_char_count = 0

    return "\n".join(lines)


def format_transcript(text: str, utterances: list | None = None) -> str:
    """
    将原始转写排版为“一句一行、自然段间空一行”。

    优先使用 ASR 原生分句和时间戳；数据缺失或覆盖不完整时，降级为标点分句。
    原始文本本身不会被修改。
    """
    raw_text = text or ""
    usable_utterances = []
    for utterance in utterances or []:
        if not isinstance(utterance, dict):
            continue
        utterance_text = str(utterance.get("text") or "").strip()
        if utterance_text:
            usable_utterances.append((utterance_text, utterance))

    # 防止把不完整或词级时间戳误当成句子，导致丢字或一字一行。
    raw_compact = re.sub(r"\s+", "", raw_text)
    utterance_compact = "".join(item[0] for item in usable_utterances)
    average_utterance_length = (
        len(utterance_compact) / len(usable_utterances)
        if usable_utterances
        else 0
    )
    has_sufficient_coverage = (
        not raw_compact
        or len(utterance_compact) >= len(raw_compact) * 0.8
    )
    has_sentence_level_granularity = average_utterance_length >= 4

    if usable_utterances and has_sufficient_coverage and has_sentence_level_granularity:
        sentences = [item[0] for item in usable_utterances]
        paragraph_breaks: set[int] = set()
        for index in range(len(usable_utterances) - 1):
            current = usable_utterances[index][1]
            following = usable_utterances[index + 1][1]
            try:
                pause_ms = float(following.get("start_time", 0)) - float(
                    current.get("end_time", 0)
                )
            except (TypeError, ValueError):
                continue
            if pause_ms >= _PARAGRAPH_PAUSE_MS:
                paragraph_breaks.add(index)
        return _format_sentence_groups(sentences, paragraph_breaks)

    source_paragraphs = [
        paragraph
        for paragraph in re.split(r"\n\s*\n+", raw_text.strip())
        if paragraph.strip()
    ]
    formatted_paragraphs = []
    for paragraph in source_paragraphs:
        formatted = _format_sentence_groups(_split_sentences(paragraph))
        if formatted:
            formatted_paragraphs.append(formatted)
    return "\n\n".join(formatted_paragraphs)


def save_result_files(
    task_id: str,
    text: str,
    utterances: list,
    optimized_text: str = None,
    *, result_dir: Path,
) -> str:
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

    # 保存纯文本
    txt_path = result_dir / "transcript.txt"
    txt_path.write_text(text, encoding="utf-8")

    # 保存用于页面展示和文档导出的排版文本，原始 ASR 文本仍保留在 transcript.txt。
    formatted_text = format_transcript(text, utterances)
    formatted_path = result_dir / "transcript_formatted.txt"
    formatted_path.write_text(formatted_text, encoding="utf-8")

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
    md_content = f"# 转写结果\n\n## 原始转写\n\n{formatted_text}\n"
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


def _on_transcribe_task_done(background_task: asyncio.Task) -> None:
    """回收后台任务引用并记录未被业务层处理的异常。"""
    _running_transcribe_tasks.discard(background_task)
    if background_task.cancelled():
        logger.info(f"后台转写任务已取消: {background_task.get_name()}")
        return
    exception = background_task.exception()
    if exception:
        logger.error(
            f"后台转写任务未处理异常: {background_task.get_name()}: {exception}",
            exc_info=(type(exception), exception, exception.__traceback__),
        )


async def run_transcribe_task(task_id: str, attempt_no: int):
    """派发时固定轮次，迟到的旧回调不能接管重试。"""
    attempt = Attempt(task_id, attempt_no)
    background_task = asyncio.create_task(
        _execute_transcribe_task(attempt), name=f"transcribe:{task_id}:{attempt_no}",
    )
    _running_transcribe_tasks.add(background_task)
    background_task.add_done_callback(_on_transcribe_task_done)


async def _claim(attempt: Attempt, operation, target: TaskStatus):
    """取消协程不会停止已在线程里执行的 SQL。等到领取结果明确，才可释放本轮。"""
    pending = asyncio.create_task(asyncio.to_thread(operation))
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        if await pending:
            await asyncio.to_thread(attempt.abort, target, "任务调度中断，请重试")
        raise


async def _execute_transcribe_task(attempt: Attempt):
    request_id_var.set(attempt.task_id)
    semaphore = _get_task_semaphore()
    acquired = False
    if not await _claim(attempt, attempt.queue, TaskStatus.QUEUED):
        return
    try:
        acquired = await _wait_for_task_slot(attempt, semaphore)
        if acquired:
            await process_transcribe_task(attempt)
    except asyncio.CancelledError:
        await asyncio.to_thread(attempt.abort, TaskStatus.QUEUED, "任务调度中断，请重试")
        raise
    except Exception:
        logger.exception("[%s] 第 %s 轮调度异常", attempt.task_id, attempt.number)
        await asyncio.to_thread(attempt.abort, TaskStatus.QUEUED, "任务调度异常，请稍后重试")
    finally:
        if acquired:
            semaphore.release()


async def _heartbeat_guardian(attempt: Attempt):
    while True:
        await asyncio.sleep(_QUEUE_HEARTBEAT_INTERVAL_SECONDS)
        try:
            if not await asyncio.to_thread(attempt.touch, TaskStatus.PROCESSING):
                return
        except Exception:
            logger.exception("[%s] 第 %s 轮心跳失败", attempt.task_id, attempt.number)


async def _prepare_source(attempt: Attempt, task: TranscribeTask) -> str:
    """复用已发布的输入文件。未完成的下载仅本轮可见。"""
    path = Path(task.file_path)
    from_url = task.task_type == TaskType.URL and task.source_url
    from_oss = task.oss_key and "_uploading" in task.file_path
    if from_url and await asyncio.to_thread(lambda: path.is_file() and path.stat().st_size > 0):
        return str(path)
    if not from_url and not from_oss:
        return str(path)

    await attempt.checkpoint()
    folder = settings.storage.dated_upload_dir / task.task_id / f"attempt-{attempt.number}"
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=False)
    try:
        if from_url:
            downloaded, title = await extract_video_from_url(
                url=task.source_url, output_dir=str(folder),
                video_id=extract_video_id(task.source_url) or task.task_id, prefer_audio=True,
            )
            path = Path(downloaded)
            task.original_filename = sanitize_filename(title or path.name)
        else:
            path = folder / f"{task.task_id}{Path(task.original_filename).suffix}"
            await asyncio.to_thread(download_to_local, task.oss_key, str(path))
        size = (await asyncio.to_thread(path.stat)).st_size
        if from_oss and size != task.file_size:
            raise BusinessException("OSS 文件下载不完整，请重新上传")
    except Exception:
        await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        raise
    try:
        await attempt.checkpoint(file_path=str(path), original_filename=task.original_filename, file_size=size)
    except AttemptStopped:
        await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        raise
    if from_oss:
        await asyncio.to_thread(cleanup_oss_file, task.task_id, task.oss_key)
    return str(path)


async def _transcribe(attempt: Attempt, task: TranscribeTask, source: str, folder: Path):
    await attempt.checkpoint()
    partial = folder / "audio.part.wav"
    audio = folder / "audio.wav"
    await extract_audio(source, str(partial))
    duration = await get_media_duration(str(partial))
    await asyncio.to_thread(attempt.reserve, duration)
    await asyncio.to_thread(partial.replace, audio)
    service = get_asr_service(task.asr_model or "doubao_v2")
    service.checkpoint = attempt.checkpoint
    await attempt.checkpoint()
    if duration > CHUNK_DURATION:
        # 即使 FFmpeg 只写完一部分就失败，也清理本轮切片。
        chunks = await asyncio.to_thread(TemporaryDirectory, dir=folder, prefix="chunks-", ignore_cleanup_errors=True)
        try:
            paths = await split_audio(str(audio), chunks.name, duration)
            result = await service.transcribe_chunks(paths)
        finally:
            await asyncio.to_thread(chunks.cleanup)
    else:
        result = await service.transcribe_local_file(str(audio))
    return audio, result


async def _enhance(attempt: Attempt, text: str) -> str | None:
    await attempt.checkpoint()
    try:
        llm = LLMTextService()
        llm.checkpoint = attempt.checkpoint
        title = await llm.generate_title(text)
    except AttemptStopped:
        raise
    except Exception:
        logger.warning("[%s] 生成标题失败，保留原始转写", attempt.task_id, exc_info=True)
        title = None
    await attempt.checkpoint(**({"smart_title": title} if title else {}))
    try:
        llm = LLMTextService()
        llm.checkpoint = attempt.checkpoint
        return await llm.optimize_text(text)
    except AttemptStopped:
        raise
    except Exception:
        logger.warning("[%s] 正文优化失败，保留原始转写", attempt.task_id, exc_info=True)
        return None


async def _process_media(attempt: Attempt, task: TranscribeTask):
    source = await _prepare_source(attempt, task)
    folder = f"attempt-{attempt.number}"
    audio_dir = settings.storage.dated_audio_dir / task.task_id / folder
    result_dir = settings.storage.dated_result_dir / task.task_id / folder
    await asyncio.to_thread(audio_dir.mkdir, parents=True, exist_ok=False)
    created_results = False
    keep_files = False
    try:
        audio, result = await _transcribe(attempt, task, source, audio_dir)
        optimized = await _enhance(attempt, result.text)
        await attempt.checkpoint()
        await asyncio.to_thread(result_dir.mkdir, parents=True, exist_ok=False)
        created_results = True
        await asyncio.to_thread(
            save_result_files, task.task_id, result.text, result.utterances, optimized, result_dir=result_dir,
        )
        # 提交结果不确定（如断线）时保留文件待核对，绝不误删已发布内容。
        keep_files = True
        try:
            await asyncio.to_thread(attempt.complete, str(audio), str(result_dir))
        except AttemptStopped:
            keep_files = False
            raise
    finally:
        if not keep_files:
            await asyncio.to_thread(shutil.rmtree, audio_dir, ignore_errors=True)
            if created_results:
                await asyncio.to_thread(shutil.rmtree, result_dir, ignore_errors=True)


async def process_transcribe_task(attempt: Attempt):
    """只有取得本轮执行权的协程能运行流水线。每一步仅使用脱离会话的输入快照。"""
    task = await _claim(attempt, attempt.start, TaskStatus.PROCESSING)
    if task is None:
        return
    if task.user_no:
        user_no_var.set(str(task.user_no))
    heartbeat = asyncio.create_task(_heartbeat_guardian(attempt))
    logger.info("[%s] 第 %s 轮开始处理，模型 %s", task.task_id, attempt.number, task.asr_model)
    try:
        await _process_media(attempt, task)
    except AttemptStopped:
        logger.info("[%s] 第 %s 轮已失效，停止处理", task.task_id, attempt.number)
        return
    except asyncio.CancelledError:
        await asyncio.to_thread(attempt.abort, TaskStatus.PROCESSING, "任务处理中断，请重试")
        raise
    except Exception as exc:
        if isinstance(exc, BusinessException):
            message = exc.message
            logger.warning("[%s] 业务错误: %s", task.task_id, message)
        else:
            message = safe_error_hint(exc)
            logger.exception("[%s] 第 %s 轮处理失败", task.task_id, attempt.number)
        await asyncio.to_thread(attempt.abort, TaskStatus.PROCESSING, message)
        return
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat
    logger.info("[%s] 第 %s 轮完成", task.task_id, attempt.number)
