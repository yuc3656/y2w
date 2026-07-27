"""SenseVoice ASR 服务（本地部署）

使用阿里达摩院 SenseVoice-Small 模型，通过 FunASR 工具包进行本地推理。
"""

import asyncio
import logging
import re
import threading
from pathlib import Path

from app.config import settings
from app.services.asr_service import BaseASRService, ASRResult

logger = logging.getLogger(__name__)

# 全局模型实例（懒加载 + 线程安全）
_model = None
_model_lock = threading.Lock()

# SenseVoice 特殊标签模式
_SENSEVOICE_TAGS = re.compile(r"<\|[^|]*\|>")


def _clean_text(text: str) -> str:
    """清理 SenseVoice 输出的特殊标签"""
    # 移除 <|zh|> <|NEUTRAL|> <|BGM|> <|withitn|> 等标签
    cleaned = _SENSEVOICE_TAGS.sub("", text)
    # 清理多余空格
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _get_model():
    """懒加载 SenseVoice 模型（线程安全）"""
    global _model
    if _model is None:
        with _model_lock:
            # 双重检查：另一个线程可能已经加载完了
            if _model is None:
                from funasr import AutoModel

                model_path = settings.sensevoice.model_path
                device = settings.sensevoice.device

                logger.info(f"Loading SenseVoice model: {model_path} on {device}...")
                _model = AutoModel(
                    model=model_path,
                    vad_model="fsmn-vad",
                    vad_kwargs={"max_single_segment_time": 30000},
                    trust_remote_code=True,
                    device=device,
                )
                logger.info("SenseVoice model loaded successfully")
    return _model


def preload_model():
    """预加载 SenseVoice 模型（应在后台线程中调用，避免阻塞事件循环）"""
    _get_model()


class SenseVoiceASRService(BaseASRService):
    """SenseVoice 本地 ASR 服务"""

    async def transcribe_local_file(self, file_path: str, heartbeat_callback=None) -> ASRResult:
        """识别本地音频文件"""
        loop = asyncio.get_event_loop()
        model = await loop.run_in_executor(None, _get_model)

        logger.info(f"SenseVoice transcribing: {file_path}")

        # 在后台线程运行 generate，同时在主线程定期发送心跳
        generate_task = loop.run_in_executor(
            None,
            lambda: model.generate(
                input=file_path,
                cache={},
                language="auto",
                use_itn=True,
                batch_size_s=60,
                merge_vad=True,
            ),
        )

        # generate 运行期间定期发心跳，防止被误判为超时
        while not generate_task.done():
            if heartbeat_callback:
                heartbeat_callback()
                logger.debug("SenseVoice generate heartbeat ok")
            await asyncio.sleep(5)

        result = await generate_task

        if not result:
            logger.warning(f"SenseVoice returned empty result for: {file_path}")
            return ASRResult(text="", utterances=[])

        # 提取文本并清理标签
        raw_text = result[0].get("text", "")
        text = _clean_text(raw_text)

        # 提取时间戳（如果存在）
        utterances = []
        timestamp = result[0].get("timestamp", [])

        if timestamp:
            for ts in timestamp:
                utterances.append({
                    "text": _clean_text(ts.get("text", "")),
                    "start_time": ts.get("start", 0),
                    "end_time": ts.get("end", 0),
                })

        logger.info(f"SenseVoice completed, text length={len(text)}, utterances={len(utterances)}")
        return ASRResult(text=text, utterances=utterances)

    async def transcribe_chunks(self, chunk_paths: list, heartbeat_callback=None) -> ASRResult:
        """顺序处理多段音频并合并识别结果"""
        results = []
        for i, chunk_path in enumerate(chunk_paths):
            logger.info(f"SenseVoice chunk {i + 1}/{len(chunk_paths)}: {chunk_path}")
            result = await self.transcribe_local_file(chunk_path, heartbeat_callback=heartbeat_callback)
            results.append(result)
            if heartbeat_callback:
                heartbeat_callback()
                logger.debug(f"SenseVoice chunk {i + 1}/{len(chunk_paths)} heartbeat ok")
            logger.info(f"SenseVoice chunk {i + 1}/{len(chunk_paths)} completed, text length={len(result.text)}")

        return self._merge_chunk_results(results)

    def _merge_chunk_results(self, chunk_results: list) -> ASRResult:
        """合并多段 ASR 结果"""
        merged_text_parts = []
        merged_utterances = []

        for result in chunk_results:
            if result.text:
                merged_text_parts.append(result.text)
            merged_utterances.extend(result.utterances)

        merged_text = "\n\n".join(merged_text_parts)
        logger.info(
            f"SenseVoice merge complete: {len(chunk_results)} chunks, "
            f"total text={len(merged_text)} chars, utterances={len(merged_utterances)}"
        )
        return ASRResult(text=merged_text, utterances=merged_utterances)
