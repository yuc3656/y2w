"""DeepSeek / 火山大模型 文本优化服务

支持对 ASR 转写结果进行文本后处理，包括：
- 智能分段
- 标点修正
- 摘要生成
- 文本润色
"""

import logging
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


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

    async def _chat_completion(self, system_prompt: str, user_prompt: str) -> str:
        """
        调用 LLM Chat Completion API

        Args:
            system_prompt: 系统提示词
            user_prompt: 用户输入

        Returns:
            LLM 回复文本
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

        async with httpx.AsyncClient(timeout=120, proxy=None) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        content = data["choices"][0]["message"]["content"]
        return content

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
            "保持原文的语义不变，但使文本更加通顺易读。具体要求：\n"
            "1. 修正标点符号，添加合适的句号、逗号、问号等\n"
            "2. 去除明显的语音识别错误和重复词\n"
            "3. 适当分段，使文本结构清晰\n"
            "4. 不要添加原文中没有的内容\n"
            "5. 直接输出优化后的文本，不要加任何说明"
        )

        result = await self._chat_completion(system_prompt, raw_text)
        logger.info(f"Text optimization completed, input_len={len(raw_text)}, output_len={len(result)}")
        return result

    async def generate_summary(self, text: str) -> str:
        """
        生成文本摘要

        Args:
            text: 原始文本

        Returns:
            摘要文本
        """
        if not text.strip():
            return ""

        system_prompt = (
            "你是一个专业的文本摘要助手。请对以下文本生成简洁的摘要，"
            "突出关键信息和要点。直接输出摘要，不要加任何说明。"
        )

        result = await self._chat_completion(system_prompt, text)
        logger.info(f"Summary generated, input_len={len(text)}, output_len={len(result)}")
        return result

    async def smart_segment(self, text: str) -> str:
        """
        智能分段：将连续的转写文本按语义进行合理分段

        Args:
            text: 原始转写文本

        Returns:
            分段后的文本
        """
        if not text.strip():
            return text

        system_prompt = (
            "你是一个文本分段助手。请根据语义将以下连续的语音转写文本进行合理分段，"
            "在每个段落的起始处添加换行符。保持原文内容不变，仅添加分段。"
            "直接输出分段后的文本，不要加任何说明。"
        )

        result = await self._chat_completion(system_prompt, text)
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
        title = result.strip().strip('"\'').strip()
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

        result = await self._chat_completion(system_prompt, raw_text)
        logger.info(f"Text proofread completed, input_len={len(raw_text)}, output_len={len(result)}")
        return result
