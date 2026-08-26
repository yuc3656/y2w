"""OpenAI 兼容大模型文本优化服务

支持对 ASR 转写结果进行文本后处理，包括：
- 智能分段
- 标点修正
- 摘要生成
- 文本润色
"""

import logging
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatCompletionResult:
    content: str
    finish_reason: Optional[str]
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]


class LLMTextService:
    """LLM 文本优化服务"""

    def __init__(self, provider_key: Optional[str] = None):
        provider_config = settings.llm.get_provider_config(provider_key)
        self.api_base = provider_config.api_base.rstrip("/")
        self.api_key = provider_config.api_key
        self.model = provider_config.model
        self.provider_key = provider_key or settings.llm.default_provider

        if not self.api_key:
            logger.warning(
                f"LLM provider '{self.provider_key}' api_key is empty. "
                "Please configure in config.yaml"
            )

    async def _chat_completion(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> ChatCompletionResult:
        """
        调用 LLM Chat Completion API

        Args:
            system_prompt: 系统提示词
            user_prompt: 用户输入

        Returns:
            LLM 回复及终止原因、token 用量
        """
        url = f"{self.api_base}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.3,
        }

        # 文本校对、优化和标题生成是确定性的编辑任务，不需要深度思考。
        # DeepSeek V4 默认开启思考模式，若不显式关闭，思考 token 会占满
        # max_tokens，导致可见正文被截断并触发原文回退保护。
        if self.provider_key == "mimo":
            payload["max_completion_tokens"] = settings.llm.max_completion_tokens
            payload["thinking"] = {
                "type": "enabled" if settings.llm.mimo_thinking_enabled else "disabled"
            }
        else:
            # 保持其他 OpenAI 兼容 provider 的兼容性。
            payload["max_tokens"] = settings.llm.max_completion_tokens
            if self.provider_key == "deepseek":
                payload["thinking"] = {"type": "disabled"}

        async with httpx.AsyncClient(
            timeout=settings.llm.request_timeout_seconds,
            proxy=None,
        ) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        choice = data["choices"][0]
        content = choice["message"].get("content") or ""
        finish_reason = choice.get("finish_reason")
        usage = data.get("usage") or {}
        result = ChatCompletionResult(
            content=content,
            finish_reason=finish_reason,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )
        logger.info(
            "LLM completion received, provider=%s, model=%s, finish_reason=%s, "
            "prompt_tokens=%s, completion_tokens=%s, input_len=%s, output_len=%s",
            self.provider_key,
            self.model,
            result.finish_reason,
            result.prompt_tokens,
            result.completion_tokens,
            len(user_prompt),
            len(result.content),
        )
        return result

    @staticmethod
    def _split_text(text: str, max_chars: int) -> list[str]:
        """按自然边界切分文本，保证原文字符不丢失、不重叠。"""
        if len(text) <= max_chars:
            return [text]

        chunks: list[str] = []
        start = 0
        preferred_boundaries = ("\n", "。", "！", "？", "；", ".", "!", "?", ";")

        while start < len(text):
            hard_end = min(start + max_chars, len(text))
            end = hard_end
            if hard_end < len(text):
                search_start = start + max_chars // 2
                boundary = max(
                    text.rfind(mark, search_start, hard_end)
                    for mark in preferred_boundaries
                )
                if boundary >= search_start:
                    end = boundary + 1

            chunks.append(text[start:end])
            start = end

        return chunks

    async def _process_chunk(
        self,
        chunk: str,
        system_prompt: str,
        operation: str,
        min_output_ratio: float,
        chunk_index: int,
        chunk_count: int,
    ) -> str:
        """处理单个文本块；检测截断/异常压缩，失败时保留原文块。"""
        retry_prompt = system_prompt
        total_attempts = settings.llm.chunk_max_retries + 1

        for attempt in range(1, total_attempts + 1):
            try:
                result = await self._chat_completion(retry_prompt, chunk)
                output_ratio = len(result.content) / max(1, len(chunk))
                # OpenAI 兼容接口正常结束通常为 stop；部分 provider 可能不返回该字段。
                # length/max_tokens/content_filter 等其他原因一律视为不完整。
                finish_reason_ok = result.finish_reason in {None, "stop"}
                output_ok = bool(result.content.strip()) and output_ratio >= min_output_ratio

                if finish_reason_ok and output_ok:
                    logger.info(
                        "%s chunk %s/%s completed, attempt=%s, input_len=%s, "
                        "output_len=%s, ratio=%.3f",
                        operation,
                        chunk_index,
                        chunk_count,
                        attempt,
                        len(chunk),
                        len(result.content),
                        output_ratio,
                    )
                    return result.content

                logger.warning(
                    "%s chunk %s/%s incomplete, attempt=%s/%s, finish_reason=%s, "
                    "input_len=%s, output_len=%s, ratio=%.3f, required_ratio=%.3f",
                    operation,
                    chunk_index,
                    chunk_count,
                    attempt,
                    total_attempts,
                    result.finish_reason,
                    len(chunk),
                    len(result.content),
                    output_ratio,
                    min_output_ratio,
                )
            except Exception as exc:
                logger.warning(
                    "%s chunk %s/%s failed, attempt=%s/%s: %s",
                    operation,
                    chunk_index,
                    chunk_count,
                    attempt,
                    total_attempts,
                    exc,
                )

            retry_prompt = (
                system_prompt
                + "\n\n上一轮输出出现截断或内容缺漏。本次必须逐句处理并完整输出输入中的所有内容，"
                "不得概括、摘要或跳过任何句子。"
            )

        logger.error(
            "%s chunk %s/%s exhausted retries; falling back to original chunk, input_len=%s",
            operation,
            chunk_index,
            chunk_count,
            len(chunk),
        )
        return chunk

    async def _process_text_in_chunks(
        self,
        text: str,
        system_prompt: str,
        operation: str,
        min_output_ratio: float,
    ) -> str:
        chunks = self._split_text(text, settings.llm.chunk_size_chars)
        logger.info(
            "%s started, input_len=%s, chunks=%s, chunk_size=%s",
            operation,
            len(text),
            len(chunks),
            settings.llm.chunk_size_chars,
        )

        results = []
        for index, chunk in enumerate(chunks, start=1):
            results.append(
                await self._process_chunk(
                    chunk=chunk,
                    system_prompt=system_prompt,
                    operation=operation,
                    min_output_ratio=min_output_ratio,
                    chunk_index=index,
                    chunk_count=len(chunks),
                )
            )

        return "".join(results)

    async def optimize_text(self, raw_text: str) -> str:
        """
        对原始转写文本进行优化：修正标点、去除重复、润色语句

        Args:
            raw_text: ASR 原始转写文本

        Returns:
            优化后的文本
        """
        if not raw_text.strip():
            return raw_text

        system_prompt = (
            "你是一个专业的文本编辑助手。你的任务是优化语音识别转写后的文本，"
            "这是一项逐句无损编辑任务，不是摘要或改写任务。必须保留原文的全部信息、顺序和细节，"
            "包括案例、数字、代码、操作步骤、解释和结论，仅使文本更加通顺易读。具体要求：\n"
            "1. 修正标点符号，添加合适的句号、逗号、问号等\n"
            "2. 修正明显的语音识别错误；只删除紧邻且完全重复的口误词\n"
            "3. 适当分段，使文本结构清晰\n"
            "4. 不要添加原文中没有的内容\n"
            "5. 严禁总结、概括、压缩、合并步骤或省略任何有效内容\n"
            "6. 直接输出优化后的完整文本，不要加标题、说明或前缀"
        )

        result = await self._process_text_in_chunks(
            text=raw_text,
            system_prompt=system_prompt,
            operation="Text optimization",
            min_output_ratio=settings.llm.optimization_min_output_ratio,
        )
        logger.info(f"Text optimization completed, input_len={len(raw_text)}, output_len={len(result)}")
        return result

    async def generate_title(self, text: str) -> str:
        """
        根据转写文本生成智能标题

        Args:
            text: 原始转写文本

        Returns:
            不超过30字的中文摘要标题
        """
        if not text.strip():
            return ""

        system_prompt = (
            "你是一个标题生成助手。请根据以下语音转写文本，生成一段简洁的中文标题，"
            "概括文本的核心主题。要求：\n"
            "1. 标题不超过30个字\n"
            "2. 突出文本的核心内容或主题\n"
            "3. 不要使用引号或其他标点包裹\n"
            "4. 直接输出标题，不要加任何说明或前缀"
        )

        result = await self._chat_completion(system_prompt, text)
        title = result.content.strip().strip('"\'').strip()
        # 截断保护，防止超长标题
        if len(title) > 50:
            title = title[:50]
        logger.info(f"Smart title generated: '{title}', input_len={len(text)}")
        return title

    async def proofread_text(self, raw_text: str) -> str:
        """
        对本地 ASR（SenseVoice）转写结果进行错字校正

        仅修正可能的错别字，不改变原文意思，保持原文结构。

        Args:
            raw_text: SenseVoice 原始转写文本

        Returns:
            校正后的文本
        """
        if not raw_text.strip():
            return raw_text

        system_prompt = (
            "你是一个专业的中文校对助手。你的任务是对语音识别（ASR）转写后的文本进行错字校正。\n\n"
            "严格要求：\n"
            "1. 只修正明显的错别字（同音字、形近字等），不要改变任何正确的字词\n"
            "2. 不要添加、删除或重组任何内容\n"
            "3. 不要修改标点符号\n"
            "4. 不要改变原文的语气、口语化表达或方言用词\n"
            "5. 如果某个词可能是正确的（如专有名词、人名、地名），保持原样\n"
            "6. 输出时保持原文的换行和分段格式完全一致\n"
            "7. 直接输出校正后的文本，绝对不要加任何说明、解释或前缀"
        )

        result = await self._process_text_in_chunks(
            text=raw_text,
            system_prompt=system_prompt,
            operation="Text proofread",
            min_output_ratio=settings.llm.proofread_min_output_ratio,
        )
        logger.info(f"Text proofread completed, input_len={len(raw_text)}, output_len={len(result)}")
        return result
