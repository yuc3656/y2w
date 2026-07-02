"""火山引擎 ASR 语音识别服务

使用豆包录音文件识别模型2.0。
火山引擎大模型录音文件识别 API v3（HTTP POST 提交 + 轮询查询）。

API 文档: https://www.volcengine.com/docs/6561/1354868
"""

import asyncio
import base64
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# 火山引擎大模型录音文件识别 API v3 地址
SUBMIT_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"

# 轮询间隔和超时
POLL_INTERVAL = 5  # 秒
POLL_TIMEOUT = 3600  # 1小时

# 连接失败重试
MAX_RETRIES = 3
RETRY_BASE_DELAY = 1  # 秒

# 音频切片时长（秒），与 audio_service.CHUNK_DURATION 保持一致
CHUNK_DURATION_SEC = 50 * 60


class ASRResult:
    """ASR 识别结果"""

    def __init__(self, text: str, utterances: list = None):
        self.text = text
        self.utterances = utterances or []

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "utterances": self.utterances,
        }


class VolcengineASRService:
    """火山引擎大模型录音文件识别服务 (API v3)"""

    def __init__(self):
        self.app_id = settings.asr.app_id
        self.access_token = settings.asr.access_token
        self.resource_id = settings.asr.resource_id

        if not self.app_id or not self.access_token:
            logger.warning(
                "ASR app_id or access_token is empty. "
                "Please configure in config.yaml"
            )

    async def _retry_post(self, url: str, *, json_data: dict, headers: dict, timeout: int = 30) -> httpx.Response:
        """带连接重试的 HTTP POST 请求"""
        last_error = None
        for attempt in range(MAX_RETRIES):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(url, json=json_data, headers=headers)
                    response.raise_for_status()
                    return response
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError) as e:
                last_error = e
                if attempt < MAX_RETRIES - 1:
                    delay = RETRY_BASE_DELAY * (2 ** attempt)
                    logger.warning(f"ASR connection failed (attempt {attempt + 1}/{MAX_RETRIES}), retrying in {delay}s: {e}")
                    await asyncio.sleep(delay)
        raise last_error

    def _build_headers_submit(self, request_id: str) -> dict:
        """构建提交任务请求头"""
        return {
            "Content-Type": "application/json",
            "X-Api-App-Key": self.app_id,
            "X-Api-Access-Key": self.access_token,
            "X-Api-Resource-Id": self.resource_id,
            "X-Api-Request-Id": request_id,
            "X-Api-Sequence": "-1",
        }

    def _build_headers_query(self, request_id: str) -> dict:
        """构建查询结果请求头"""
        return {
            "Content-Type": "application/json",
            "X-Api-App-Key": self.app_id,
            "X-Api-Access-Key": self.access_token,
            "X-Api-Resource-Id": self.resource_id,
            "X-Api-Request-Id": request_id,
        }

    def _parse_submit_response(self, response: httpx.Response, request_id: str) -> str:
        """
        解析提交任务响应

        v3 API 的提交结果在 Response Header 中:
        - X-Api-Status-Code: 20000000 表示成功
        - X-Api-Message: OK 表示成功

        Returns:
            request_id（作为后续查询的 task_id）
        """
        status_code = response.headers.get("X-Api-Status-Code", "")
        message = response.headers.get("X-Api-Message", "")
        logid = response.headers.get("X-Tt-Logid", "")

        if status_code == "20000000":
            logger.info(f"ASR task submitted successfully, request_id={request_id}, logid={logid}")
            return request_id
        else:
            raise RuntimeError(
                f"ASR submit failed: status_code={status_code}, message={message}, logid={logid}"
            )

    def _parse_query_response(self, response: httpx.Response) -> dict:
        """
        解析查询结果响应

        v3 API 的查询结果在 Response Header + Body 中:
        - Header X-Api-Status-Code: 20000000=成功, 20000001=处理中, 20000002=排队中
        - Body: 包含识别结果
        """
        status_code = response.headers.get("X-Api-Status-Code", "")
        message = response.headers.get("X-Api-Message", "")
        logid = response.headers.get("X-Tt-Logid", "")

        result = {
            "status_code": status_code,
            "message": message,
            "logid": logid,
            "completed": False,
            "data": None,
        }

        # 成功完成
        if status_code == "20000000":
            try:
                body = response.json()
                result["completed"] = True
                result["data"] = body
            except Exception:
                logger.warning(f"ASR query returned success but body parse failed, logid={logid}")
            return result

        # 处理中 / 排队中
        if status_code in ("20000001", "20000002"):
            logger.debug(f"ASR task processing, status_code={status_code}, logid={logid}")
            return result

        # 静音音频（无语音内容）
        if status_code == "20000003":
            result["completed"] = True
            result["data"] = {"result": {"text": "", "utterances": []}, "audio_info": {"duration": 0}}
            return result

        # 错误
        raise RuntimeError(
            f"ASR query failed: status_code={status_code}, message={message}, logid={logid}"
        )

    async def submit_task(self, audio_url: str) -> str:
        """
        提交录音文件识别任务（通过 URL）

        Args:
            audio_url: 音频文件的 URL

        Returns:
            任务 ID (request_id)
        """
        request_id = str(uuid.uuid4())

        payload = {
            "user": {
                "uid": "y2w_user",
            },
            "audio": {
                "format": "wav",
                "url": audio_url,
            },
            "request": {
                "model_name": "bigmodel",
                "enable_itn": True,
                "enable_punc": True,
                "show_utterances": True,
            },
        }

        headers = self._build_headers_submit(request_id)

        response = await self._retry_post(SUBMIT_URL, json_data=payload, headers=headers, timeout=30)

        return self._parse_submit_response(response, request_id)

    async def query_result(self, request_id: str) -> dict:
        """
        查询识别结果

        Args:
            request_id: 提交时使用的 request_id

        Returns:
            解析后的结果字典
        """
        headers = self._build_headers_query(request_id)

        response = await self._retry_post(QUERY_URL, json_data={}, headers=headers, timeout=30)

        return self._parse_query_response(response)

    def _extract_result(self, data: dict) -> ASRResult:
        """从 v3 API 查询结果中提取文本和分句信息"""
        result = data.get("result", {})
        full_text = result.get("text", "")
        utterances = []

        for utt in result.get("utterances", []):
            utterances.append({
                "text": utt.get("text", ""),
                "start_time": utt.get("start_time", 0),
                "end_time": utt.get("end_time", 0),
            })

        return ASRResult(text=full_text, utterances=utterances)

    async def transcribe_file(self, audio_url: str) -> ASRResult:
        """
        通过 URL 提交录音文件识别并等待结果

        Args:
            audio_url: 音频文件 URL

        Returns:
            ASRResult 识别结果
        """
        task_id = await self.submit_task(audio_url)

        # 轮询等待结果
        start_time = time.time()
        while time.time() - start_time < POLL_TIMEOUT:
            result = await self.query_result(task_id)

            if result["completed"]:
                asr_result = self._extract_result(result["data"])
                logger.info(f"ASR task completed, text length={len(asr_result.text)}")
                return asr_result

            # 仍在处理中
            await asyncio.sleep(POLL_INTERVAL)

        raise TimeoutError(f"ASR task {task_id} timed out after {POLL_TIMEOUT}s")

    async def transcribe_local_file(self, file_path: str) -> ASRResult:
        """
        识别本地音频文件（通过 base64 编码提交）

        注意：大模型录音文件识别 v3 API 支持通过 audio.data 字段
        传递 base64 编码的音频数据。

        Args:
            file_path: 本地音频文件路径

        Returns:
            ASRResult 识别结果
        """
        file_data = Path(file_path).read_bytes()
        audio_base64 = base64.b64encode(file_data).decode("utf-8")
        request_id = str(uuid.uuid4())

        # 根据文件后缀推断格式
        ext = Path(file_path).suffix.lower().lstrip(".")
        audio_format = ext if ext in ("wav", "mp3", "ogg", "raw") else "wav"

        payload = {
            "user": {
                "uid": "y2w_user",
            },
            "audio": {
                "format": audio_format,
                "data": audio_base64,
            },
            "request": {
                "model_name": "bigmodel",
                "enable_itn": True,
                "enable_punc": True,
                "show_utterances": True,
            },
        }

        headers = self._build_headers_submit(request_id)

        logger.info(f"Submitting local file: {file_path}, size={len(file_data)} bytes, format={audio_format}")

        response = await self._retry_post(SUBMIT_URL, json_data=payload, headers=headers, timeout=120)

        task_id = self._parse_submit_response(response, request_id)

        # 轮询等待结果
        start_time = time.time()
        while time.time() - start_time < POLL_TIMEOUT:
            result = await self.query_result(task_id)

            if result["completed"]:
                asr_result = self._extract_result(result["data"])
                logger.info(f"ASR local file task completed, text length={len(asr_result.text)}")
                return asr_result

            # 仍在处理中
            await asyncio.sleep(POLL_INTERVAL)

        raise TimeoutError(f"ASR task {task_id} timed out after {POLL_TIMEOUT}s")

    async def transcribe_chunks(self, chunk_paths: list) -> ASRResult:
        """顺序处理多段音频并合并识别结果"""
        results = []
        for i, chunk_path in enumerate(chunk_paths):
            logger.info(f"ASR chunk {i + 1}/{len(chunk_paths)}: {chunk_path}")
            result = await self.transcribe_local_file(chunk_path)
            results.append(result)
            logger.info(f"ASR chunk {i + 1}/{len(chunk_paths)} completed, text length={len(result.text)}")

        return self._merge_chunk_results(results)

    def _merge_chunk_results(self, chunk_results: list) -> ASRResult:
        """合并多段 ASR 结果：拼接文本 + 调整时间戳偏移"""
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

            cumulative_offset_ms += CHUNK_DURATION_SEC * 1000

        merged_text = "\n\n".join(merged_text_parts)
        logger.info(
            f"ASR merge complete: {len(chunk_results)} chunks, "
            f"total text={len(merged_text)} chars, utterances={len(merged_utterances)}"
        )
        return ASRResult(text=merged_text, utterances=merged_utterances)
