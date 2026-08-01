"""Faster-Whisper ASR 服务（本地部署）

使用 Faster-Whisper 进行本地语音识别，支持词级时间戳。
"""

import asyncio
import logging
import threading
from pathlib import Path

from app.config import settings
from app.services.asr_service import BaseASRService, ASRResult

logger = logging.getLogger(__name__)

# 全局模型实例（懒加载 + 线程安全）
_model = None
_model_lock = threading.Lock()


def _get_model():
    """懒加载 Faster-Whisper 模型（线程安全）"""
    global _model
    if _model is None:
        with _model_lock:
            # 双重检查：另一个线程可能已经加载完了
            if _model is None:
                from faster_whisper import WhisperModel

                cfg = settings.faster_whisper
                model_size = cfg.model_size
                device = cfg.device
                compute_type = cfg.compute_type

                logger.info(f"Loading Faster-Whisper model: {model_size} on {device} ({compute_type})...")
                _model = WhisperModel(
                    model_size,
                    device=device,
                    compute_type=compute_type,
                )
                logger.info("Faster-Whisper model loaded successfully")
    return _model


def preload_model():
    """预加载 Faster-Whisper 模型（应在后台线程中调用，避免阻塞事件循环）"""
    _get_model()


class FasterWhisperASRService(BaseASRService):
    """Faster-Whisper 本地 ASR 服务"""

    async def transcribe_local_file(self, file_path: str, heartbeat_callback=None) -> ASRResult:
        """识别本地音频文件"""
        loop = asyncio.get_event_loop()
        model = await loop.run_in_executor(None, _get_model)

        cfg = settings.faster_whisper
        language = cfg.language if cfg.language else None

        logger.info(f"Faster-Whisper transcribing: {file_path}")

        # 在后台线程运行 transcribe，同时在主线程定期发送心跳
        def _transcribe():
            segments, info = model.transcribe(
                file_path,
                language=language,
                beam_size=5,
                word_timestamps=True,
                vad_filter=True,
            )
            # 收集所有 segments
            segments_list = list(segments)
            return segments_list, info

        transcribe_task = loop.run_in_executor(None, _transcribe)

        # transcribe 运行期间定期发心跳，防止被误判为超时
        while not transcribe_task.done():
            if heartbeat_callback:
                heartbeat_callback()
                logger.debug("Faster-Whisper transcribe heartbeat ok")
            await asyncio.sleep(5)

        segments_list, info = await transcribe_task

        # 提取文本和时间戳
        full_text_parts = []
        utterances = []

        for segment in segments_list:
            segment_text = segment.text.strip()
            if segment_text:
                full_text_parts.append(segment_text)
                # 使用 segment 时间范围作为 utterance 时间戳
                utterances.append({
                    "text": segment_text,
                    "start_time": int(segment.start * 1000),  # 转换为毫秒
                    "end_time": int(segment.end * 1000),
                })

        full_text = " ".join(full_text_parts)

        logger.info(f"Faster-Whisper completed, text length={len(full_text)}, utterances={len(utterances)}")
        return ASRResult(text=full_text, utterances=utterances)

    async def transcribe_chunks(self, chunk_paths: list, heartbeat_callback=None) -> ASRResult:
        """顺序处理多段音频并合并识别结果"""
        results = []
        for i, chunk_path in enumerate(chunk_paths):
            logger.info(f"Faster-Whisper chunk {i + 1}/{len(chunk_paths)}: {chunk_path}")
            result = await self.transcribe_local_file(chunk_path, heartbeat_callback=heartbeat_callback)
            results.append(result)
            if heartbeat_callback:
                heartbeat_callback()
                logger.debug(f"Faster-Whisper chunk {i + 1}/{len(chunk_paths)} heartbeat ok")
            logger.info(f"Faster-Whisper chunk {i + 1}/{len(chunk_paths)} completed, text length={len(result.text)}")

        return self._merge_chunk_results(results)

    def _merge_chunk_results(self, chunk_results: list) -> ASRResult:
        """合并多段 ASR 结果"""
        merged_text_parts = []
        merged_utterances = []
        cumulative_offset_ms = 0

        for result in chunk_results:
            if result.text:
                merged_text_parts.append(result.text)

            for utt in result.utterances:
                offset_utt = dict(utt)
                offset_utt["start_time"] = utt["start_time"] + cumulative_offset_ms
                offset_utt["end_time"] = utt["end_time"] + cumulative_offset_ms
                merged_utterances.append(offset_utt)

            # 累计偏移（假设每段 50 分钟，与 audio_service.CHUNK_DURATION 一致）
            cumulative_offset_ms += 50 * 60 * 1000

        merged_text = "\n\n".join(merged_text_parts)
        logger.info(
            f"Faster-Whisper merge complete: {len(chunk_results)} chunks, "
            f"total text={len(merged_text)} chars, utterances={len(merged_utterances)}"
        )
        return ASRResult(text=merged_text, utterances=merged_utterances)
