"""音频提取服务 - 使用 FFmpeg 从视频中提取音频"""

import asyncio
import logging
import subprocess
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

# 视频文件扩展名
VIDEO_EXTENSIONS = set(settings.supported_formats.video)


def is_video_file(file_path: str) -> bool:
    """判断文件是否为视频格式"""
    ext = Path(file_path).suffix.lower()
    return ext in VIDEO_EXTENSIONS


def _run_extract_audio(video_path: str, output_path: str) -> str:
    """同步执行 FFmpeg 音频提取"""
    ffmpeg_cmd = settings.ffmpeg.path

    cmd = [
        ffmpeg_cmd,
        "-i", video_path,
        "-vn",                   # 不处理视频
        "-acodec", "pcm_s16le",  # 16-bit PCM 编码
        "-ar", "16000",          # 16kHz 采样率（ASR 推荐）
        "-ac", "1",              # 单声道
        "-y",                    # 覆盖已有文件
        output_path,
    ]

    logger.info(f"Extracting audio: {' '.join(cmd)}")

    result = subprocess.run(
        cmd,
        capture_output=True,
        timeout=600,
    )

    if result.returncode != 0:
        error_msg = result.stderr.decode("utf-8", errors="replace")
        logger.error(f"FFmpeg error: {error_msg}")
        raise RuntimeError(f"FFmpeg audio extraction failed: {error_msg}")

    if not Path(output_path).exists():
        raise RuntimeError("Audio extraction completed but output file not found")

    logger.info(f"Audio extracted successfully: {output_path}")
    return output_path


async def extract_audio(video_path: str, output_path: str) -> str:
    """
    从视频文件中提取音频轨道

    使用 asyncio.to_thread 在线程池中执行同步 FFmpeg 调用，
    避免 Windows 上 asyncio subprocess 的 NotImplementedError 问题。
    """
    return await asyncio.to_thread(_run_extract_audio, video_path, output_path)


def _run_get_duration(file_path: str) -> float:
    """同步执行 ffprobe 获取时长"""
    ffmpeg_path = Path(settings.ffmpeg.path)
    ffprobe_cmd = str(ffmpeg_path.parent / ffmpeg_path.name.replace("ffmpeg", "ffprobe"))

    cmd = [
        ffprobe_cmd,
        "-i", file_path,
        "-show_entries", "format=duration",
        "-v", "quiet",
        "-of", "csv=p=0",
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        timeout=30,
    )

    if result.returncode == 0 and result.stdout:
        try:
            return float(result.stdout.decode().strip())
        except ValueError:
            pass

    logger.warning(f"Could not get duration for {file_path}")
    return 0.0


# 切片时长（秒），给豆包 1 小时限制留 10 分钟容错
CHUNK_DURATION = 50 * 60


def _run_split_audio(input_path: str, output_dir: str, total_duration: float) -> list:
    """将 PCM WAV 音频按 CHUNK_DURATION 切分为多段"""
    ffmpeg_cmd = settings.ffmpeg.path
    chunks = []
    start = 0.0
    chunk_index = 0

    while start < total_duration:
        chunk_index += 1
        chunk_name = f"chunk_{chunk_index:03d}.wav"
        chunk_path = str(Path(output_dir) / chunk_name)

        cmd = [
            ffmpeg_cmd,
            "-ss", str(start),
            "-i", input_path,
            "-t", str(CHUNK_DURATION),
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            "-y",
            chunk_path,
        ]

        logger.info(f"Splitting audio chunk {chunk_index}: start={start}s")

        result = subprocess.run(cmd, capture_output=True, timeout=300)
        if result.returncode != 0:
            error = result.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg audio split failed at chunk {chunk_index}: {error}")

        if not Path(chunk_path).exists():
            raise RuntimeError(f"Chunk {chunk_index} not created")

        chunks.append(chunk_path)
        start += CHUNK_DURATION

    logger.info(f"Audio split complete: {len(chunks)} chunks generated")
    return chunks


async def split_audio(input_path: str, output_dir: str, total_duration: float) -> list:
    """异步切分音频文件，返回按时间顺序排列的段文件路径列表"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    return await asyncio.to_thread(_run_split_audio, input_path, output_dir, total_duration)


async def get_media_duration(file_path: str) -> float:
    """
    获取音视频文件时长（秒）

    使用 asyncio.to_thread 在线程池中执行同步 ffprobe 调用。
    """
    return await asyncio.to_thread(_run_get_duration, file_path)
