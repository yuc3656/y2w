"""OpenAI 兼容大模型文本优化服务

支持对 ASR 转写结果进行文本后处理，包括：
- 智能分段
- 标点修正
- 摘要生成
- 文本润色
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional

import httpx

from app.config import settings
from app.services.language_service import (
    detect_script,
    foreign_script_ratio,
    is_language_drift,
    language_directive,
)
from app.services.optimization_guard import looks_like_meta_comment

logger = logging.getLogger(__name__)


TRANSCRIPT_TYPE_RULES = {
    "dialogue": (
        "多人对话、访谈、会议或问答",
        "按说话轮次组织内容。每个说话轮次必须单独成段，段落之间必须保留一个空行，问题与回答分别成段；"
        "禁止使用空格或连续成对引号把多个说话轮次串在同一行；"
        "只有原文明确出现身份或称呼时才使用姓名、角色标签，否则不要编造说话人姓名或编号。"
        "保留自然对话语气，但清理无意义的口头禅和紧邻重复。",
    ),
    "tutorial": (
        "教程、课程演示或操作指导",
        "按操作顺序和知识步骤组织内容。每个关键步骤单独成段，完整保留命令、参数、数字、"
        "前置条件、注意事项和结果；原文存在明确步骤时可以使用编号，但不要虚构步骤。",
    ),
    "explanation": (
        "科普、知识讲解或主题分析",
        "按主题和知识点组织内容。概念、原理、原因、案例和结论发生转换时另起一段，"
        "让每段只承载一个中心意思，并保留必要的解释链条。",
    ),
    "monologue": (
        "独白、演讲、工作汇报或个人叙述",
        "按话题、论点或时间顺序组织内容。话题转换、阶段变化、观点与例证切换时另起一段，"
        "避免把整段发言堆成一个超长段落。",
    ),
    "mixed": (
        "混合类型",
        "按局部内容采用合适规则：对话按说话轮次分段，操作说明按步骤分段，知识讲解按主题分段，"
        "独白或汇报按话题分段。不同结构之间必须另起一段。",
    ),
}


@dataclass(frozen=True)
class ChatCompletionResult:
    content: str
    finish_reason: Optional[str]
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]


class LLMCompletionTruncatedError(RuntimeError):
    """模型多次达到服务端输出上限，无法生成完整文本。"""


class LLMOutputUnusableError(RuntimeError):
    """模型没有产出正文，只回了对原文的说明/索取素材。

    抛给调用方是刻意的：两个调用点都把优化文本当**可选**结果（失败只记日志、
    不写 optimized.txt），所以这里宁可不产出文件，也不要把一句"请提供有效语音内容"
    当成用户文档的正文存下来、再导出进 Markdown。
    """


# 一个语义段最多允许的请求数（含截断递归拆分的所有子请求）。
# 语义段已被 `optimization_segment_target_chars`（9000 字）切好，而输出上限 8192 tokens
# 足够覆盖 9000 字正文——所以一次截断之后按语义边界一分为三（每组约 4500 字）必然够用，
# 真实场景最多 4 个请求。出现第 12 个请求只可能是模型在膨胀或退化：实测一段 7057 字的
# 纯噪声转写会让模型一直重复语气词撞满 max_tokens，再拆再撞；没有这个上限，
# 6 层拆分最坏会扇出上百个请求、几十万 token。
MAX_REQUESTS_PER_SEGMENT = 12


class LLMTextService:
    """LLM 文本优化服务"""

    checkpoint = None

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
        if self.checkpoint:
            await self.checkpoint()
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
            "temperature": settings.llm.temperature,
        }

        # 文本优化和标题生成是确定性的编辑任务，不需要深度思考。
        # 不设置 max_tokens，让各 provider 按模型自身能力决定最大输出长度。
        if self.provider_key == "mimo":
            payload["thinking"] = {
                "type": "enabled" if settings.llm.mimo_thinking_enabled else "disabled"
            }
        elif self.provider_key == "deepseek":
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
    def _build_type_detection_sample(text: str, max_chars: int) -> str:
        """从长转写的开头、中间和结尾抽取代表性样本用于类型判断。"""
        text = text.strip()
        if len(text) <= max_chars:
            return text

        section_size = max_chars // 3
        middle_start = max(0, (len(text) - section_size) // 2)
        return (
            f"[开头片段]\n{text[:section_size]}\n\n"
            f"[中间片段]\n{text[middle_start:middle_start + section_size]}\n\n"
            f"[结尾片段]\n{text[-section_size:]}"
        )

    @staticmethod
    def _split_at_semantic_boundaries(text: str, target_chars: int) -> list[str]:
        """优先沿句末或换行拆分长文本，target_chars 只是软目标而非固定切片长度。"""
        text = text.strip()
        if not text or len(text) <= target_chars:
            return [text] if text else []

        boundary_positions = [
            match.end() for match in re.finditer(r"[。！？!?；;\n]+", text)
        ]
        segments: list[str] = []
        start = 0
        text_len = len(text)

        while text_len - start > target_chars:
            ideal_end = start + target_chars
            earliest_end = start + max(target_chars // 2, 1)
            candidates = [
                position
                for position in boundary_positions
                if earliest_end <= position <= ideal_end
            ]
            split_at = candidates[-1] if candidates else ideal_end
            segment = text[start:split_at].strip()
            if segment:
                segments.append(segment)
            start = split_at

        tail = text[start:].strip()
        if tail:
            segments.append(tail)
        return segments

    @staticmethod
    def _normalize_dialogue_paragraphs(text: str) -> str:
        """统一对话段落；兼容模型用连续中文引号代替换行的输出。"""
        normalized = text.strip()
        has_quote_chain = re.search(r"(?<=”)[ \t]*(?=“)", normalized) is not None
        normalized = re.sub(r"(?<=”)[ \t]*(?=“)", "\n\n", normalized)

        nonempty_lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        if len(nonempty_lines) > 1:
            normalized = "\n\n".join(nonempty_lines)

        normalized = re.sub(r"\n(?:[ \t]*\n)+", "\n\n", normalized).strip()
        if has_quote_chain:
            paragraphs = [part.strip() for part in normalized.split("\n\n") if part.strip()]
            wrapped_count = sum(
                part.startswith("“") and part.endswith("”") for part in paragraphs
            )
            if paragraphs and wrapped_count / len(paragraphs) >= 0.8:
                normalized = "\n\n".join(
                    part[1:-1].strip()
                    if part.startswith("“") and part.endswith("”")
                    else part
                    for part in paragraphs
                )
        return normalized

    @staticmethod
    def _paragraph_count(text: str) -> int:
        return len([part for part in re.split(r"\n\s*\n", text) if part.strip()])

    async def _ensure_dialogue_paragraphs(self, text: str, segment_label: str) -> str:
        """保证对话实际分段；格式不合格时仅做一次保真重排。"""
        normalized = self._normalize_dialogue_paragraphs(text)
        if len(normalized) < 300 or self._paragraph_count(normalized) > 1:
            return normalized

        logger.warning(
            "Dialogue output has no paragraph breaks for %s, retrying format-only pass, output_len=%s",
            segment_label,
            len(normalized),
        )
        result = await self._chat_completion(
            "你是对话文本格式校正器。只能调整换行，禁止增删、改写、概括、翻译任何文字，"
            "必须逐字保留原文语言（原文是英文就输出英文，不要翻成中文）。"
            "识别说话轮次、问答切换和发言转换，每个说话轮次单独成段，段落之间保留一个空行。"
            "禁止添加说话人姓名、编号、引号、标题或说明，直接输出完整正文。",
            normalized,
        )
        if result.finish_reason in {"length", "max_tokens"}:
            raise LLMCompletionTruncatedError(
                f"Dialogue format pass was truncated for {segment_label}"
            )

        reformatted = self._normalize_dialogue_paragraphs(result.content)
        if self._paragraph_count(reformatted) <= 1:
            raise RuntimeError(
                f"Dialogue formatting validation failed for {segment_label}: no paragraph breaks"
            )
        return reformatted

    async def _edit_whole_text(
        self,
        system_prompt: str,
        text: str,
        segment_label: str,
        instruction: str,
        tag: str,
        kind: str,
        split_depth: int = 0,
        allow_split_retry: bool = True,
        budget: Optional[dict] = None,
    ) -> str:
        """对一段原文做「输出长度需覆盖输入全文」的编辑（优化）。

        这类任务的输出长度与输入正相关，单次请求容易撞上服务端 max_tokens
        上限（如 8192）而被静默截断。因此一旦 finish_reason 表示截断，
        就丢弃这份半截结果、按语义边界缩小原文重试，
        绝不把残缺文本当作成功结果返回给调用方。

        `allow_split_retry=False` 用于"重试性"调用（正文重做）：那是第二意见，
        不该再沿截断分支递归拆分。

        `budget` 是整段共享的请求计数（每次顶层调用新建），用来兜住退化输入把
        递归拆分放大成上百次请求，见 `MAX_REQUESTS_PER_SEGMENT`。
        """
        if budget is None:
            budget = {"requests": 0}
        budget["requests"] += 1
        if budget["requests"] > MAX_REQUESTS_PER_SEGMENT:
            raise LLMCompletionTruncatedError(
                f"Truncation retry budget exhausted for {segment_label}: "
                f"{budget['requests']} requests, input_len={len(text)}"
            )

        user_prompt = (
            f"以下是完整转写中的{segment_label}。{instruction}"
            "不要添加段号、说明、开场语或结尾语。\n\n"
            f"<{tag}>\n{text}\n</{tag}>"
        )
        result = await self._chat_completion(system_prompt, user_prompt)
        if result.finish_reason not in {"length", "max_tokens"}:
            if not result.content.strip():
                raise RuntimeError(f"LLM returned empty {kind} for {segment_label}")
            return result.content.strip()

        if not allow_split_retry or split_depth >= 6 or len(text) < 1200:
            raise LLMCompletionTruncatedError(
                f"LLM output remained truncated for {segment_label}: "
                f"finish_reason={result.finish_reason}, input_len={len(text)}"
            )

        retry_segments = self._split_at_semantic_boundaries(
            text,
            max(len(text) // 2, 1),
        )
        if len(retry_segments) < 2:
            raise LLMCompletionTruncatedError(
                f"Unable to split truncated {segment_label}, input_len={len(text)}"
            )

        logger.warning(
            "LLM output truncated for %s, discarding partial output and retrying "
            "with %s smaller semantic segments, input_len=%s, completion_tokens=%s",
            segment_label,
            len(retry_segments),
            len(text),
            result.completion_tokens,
        )
        completed_segments = []
        for index, retry_text in enumerate(retry_segments, start=1):
            completed_segments.append(
                await self._edit_whole_text(
                    system_prompt,
                    retry_text,
                    f"{segment_label}的子段 {index}/{len(retry_segments)}",
                    instruction,
                    tag,
                    kind,
                    split_depth + 1,
                    allow_split_retry,
                    budget,
                )
            )
        return "\n\n".join(completed_segments)

    async def _optimize_segment(
        self,
        system_prompt: str,
        text: str,
        segment_label: str,
        split_depth: int = 0,
        allow_split_retry: bool = True,
    ) -> str:
        """优化一个语义段；若服务端截断，则丢弃半截输出并缩小原文后重试。"""
        return await self._edit_whole_text(
            system_prompt,
            text,
            segment_label,
            instruction="只整理并输出本段正文、保持原文语言不要翻译，",
            tag="待优化正文",
            kind="optimization",
            split_depth=split_depth,
            allow_split_retry=allow_split_retry,
        )

    async def _guard_meta_comment(
        self,
        system_prompt: str,
        source_text: str,
        optimized_text: str,
        segment_label: str,
    ) -> Optional[str]:
        """输出若是"评价原文"而不是正文，就明确要求出正文再试一次；仍不行返回 None。

        返回 None 表示这一段没有可用正文。丢掉它比把一句"请提供有效语音内容"写进
        `optimized.txt` 好得多——调用方据此不生成结果文件，前端直接不显示「优化文本」标签。
        判据见 `optimization_guard.py`（纯函数，不调模型）。
        """
        if not looks_like_meta_comment(optimized_text):
            return optimized_text

        logger.warning(
            "Optimized segment is a meta comment for %s: %r",
            segment_label,
            optimized_text[:80],
        )
        retry_prompt = (
            f"{system_prompt}\n\n"
            "【重要】待处理的是语音识别直接产出的原始结果，允许混乱、重复、缺标点。"
            "请把其中能辨认的内容整理成正文并直接输出；"
            "不要评价原文的质量，不要说明你做了什么，不要提建议，不要要求用户补充素材。"
            "即使原文很零碎，也要输出你整理出的那部分内容，不要输出任何解释。"
        )
        try:
            retried = await self._optimize_segment(
                retry_prompt,
                source_text,
                f"{segment_label}（正文重试）",
                # 只给一次机会：重试性调用不再沿截断分支递归拆分，否则纯噪声转写会让模型
                # 一直重复到撞满 max_tokens，一次重试被放大成十几次请求
                allow_split_retry=False,
            )
        except Exception as exc:  # noqa: BLE001 - 重试失败不该让整篇优化失败
            logger.warning(
                "Meta-comment retry failed for %s, dropping segment: %s",
                segment_label,
                exc,
            )
            return None

        if looks_like_meta_comment(retried):
            logger.warning(
                "Segment %s still returned only an explanation, dropping it: %r",
                segment_label,
                retried[:80],
            )
            return None
        return retried

    async def _guard_segment_language(
        self,
        system_prompt: str,
        source_text: str,
        optimized_text: str,
        segment_label: str,
    ) -> str:
        """段落级语言复核：输出明显跑到另一种语言时，带更强约束重做一次。

        提示词里的语言规则是第一道闸，但模型仍可能把某一段"顺手"译掉——用户实际撞见的
        就是同一篇正文里一段中文一段英文。这里在本地判一次语言（纯字符占比，不调模型），
        只在真的跑偏时重做，正常情况零成本。

        重做失败或仍跑偏都只是记 warning 并保留手头这份结果：语言不一致是可读性问题，
        不值得让整篇任务因为一个启发式判定而失败。
        """
        source_script = detect_script(source_text)
        if not is_language_drift(source_script, optimized_text):
            return optimized_text

        logger.warning(
            "Optimized segment language drifted for %s: source=%s, foreign_ratio=%.2f, "
            "retrying once with stricter directive",
            segment_label,
            source_script,
            foreign_script_ratio(source_script, optimized_text),
        )
        retry_prompt = (
            f"{system_prompt}\n\n"
            "【语言复核】上一版输出把部分内容写成了另一种语言，这是错误的。"
            f"{language_directive(source_script)}"
            "这一次请重新输出本段正文，逐句沿用原文语言，只改标点、词句和分段，不要翻译任何一句。"
        )
        try:
            retried = await self._optimize_segment(
                retry_prompt,
                source_text,
                f"{segment_label}（语言复核）",
            )
        except Exception as exc:
            logger.warning(
                "Language retry failed for %s, keeping first output: %s",
                segment_label,
                exc,
            )
            return optimized_text

        if is_language_drift(source_script, retried):
            logger.warning(
                "Language drift persisted for %s after retry: foreign_ratio=%.2f",
                segment_label,
                foreign_script_ratio(source_script, retried),
            )
        return retried

    async def detect_transcript_type(self, raw_text: str) -> str:
        """识别转写的主要内容类型，失败时回退到混合类型。"""
        sample = self._build_type_detection_sample(
            raw_text,
            settings.llm.type_detection_sample_chars,
        )
        system_prompt = (
            "你是语音转写内容分类器。请判断输入主要属于哪种表达结构，只输出一个英文标签，"
            "不要解释、不要添加标点：\n"
            "dialogue：多人对话、访谈、会议讨论、问答\n"
            "tutorial：教程、课程演示、操作指导、分步骤教学\n"
            "explanation：科普、知识讲解、主题分析\n"
            "monologue：独白、演讲、工作汇报、个人叙述\n"
            "mixed：明显混合了两种或更多结构，无法确定单一主类型"
        )

        try:
            result = await self._chat_completion(system_prompt, sample)
        except Exception as exc:
            logger.warning("Transcript type detection failed, using mixed: %s", exc)
            return "mixed"

        normalized = result.content.strip().lower()
        match = re.search(
            r"\b(dialogue|tutorial|explanation|monologue|mixed)\b",
            normalized,
        )
        if match:
            transcript_type = match.group(1)
        else:
            chinese_aliases = {
                "对话": "dialogue",
                "访谈": "dialogue",
                "教程": "tutorial",
                "科普": "explanation",
                "讲解": "explanation",
                "独白": "monologue",
                "汇报": "monologue",
                "混合": "mixed",
            }
            transcript_type = next(
                (value for key, value in chinese_aliases.items() if key in normalized),
                "mixed",
            )

        logger.info(
            "Transcript type detected: type=%s, sample_len=%s, raw_response=%r",
            transcript_type,
            len(sample),
            result.content[:80],
        )
        return transcript_type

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

        transcript_type = await self.detect_transcript_type(raw_text)
        type_name, type_rule = TRANSCRIPT_TYPE_RULES[transcript_type]
        source_script = detect_script(raw_text)
        system_prompt = (
            "你是专业的语音转写编辑。请把原始转写整理成忠实、自然、易读的正文。\n"
            f"已识别的转写类型：{type_name}。\n"
            f"类型专项规则：{type_rule}\n\n"
            "语言规则（最高优先级，优先于以下所有规则）：\n"
            f"1. {language_directive(source_script)}\n"
            "2. 不要翻译。原文是英文就整篇英文，原文是中文就整篇中文，原文本身就中英混排就"
            "按各段原本的语言保持原样；这套规则是用中文写的，但它只描述怎么改，"
            "不决定输出用什么语言。\n"
            "3. 专有名词、产品名、人名、代码、命令、参数保留原文写法；原文本来就夹着的外语词"
            "（例如中文里的英文术语）照原样保留，不要为了统一语言去翻译、音译或删除它们。\n\n"
            "通用编辑规则：\n"
            "1. 保留原文的事实、观点、顺序、数字、专有名词、案例、步骤和结论，不要总结或省略有效内容。\n"
            "2. 修正明显的语音识别错误和标点，适度清理无意义的语气词、口头禅及紧邻重复，"
            "但不要改变原意或凭空补充信息。\n"
            "3. 必须重新组织段落，不要照搬原始转写中可能不合理的换行。使用空行分隔段落；"
            "通常每段表达一个中心意思、包含1至6句，避免出现数千字不换行的超长段落。\n"
            "4. 遇到说话人切换、问答转换、操作步骤变化、主题转换或时间阶段变化时，必须另起一段。\n"
            "5. 不要添加原文没有的标题、章节名、说明、前缀或总结。\n"
            "6. 直接输出整理后的完整正文。"
        )

        source_segments = self._split_at_semantic_boundaries(
            raw_text,
            settings.llm.optimization_segment_target_chars,
        )
        logger.info(
            "Text optimization planned, type=%s, input_len=%s, semantic_segments=%s",
            transcript_type,
            len(raw_text),
            len(source_segments),
        )

        optimized_segments = []
        dropped_segments = 0
        for index, source_segment in enumerate(source_segments, start=1):
            segment_label = f"第 {index}/{len(source_segments)} 个语义段"
            optimized_segment = await self._optimize_segment(
                system_prompt,
                source_segment,
                segment_label,
            )
            optimized_segment = await self._guard_meta_comment(
                system_prompt,
                source_segment,
                optimized_segment,
                segment_label,
            )
            if optimized_segment is None:
                # 这一段模型只肯评价原文（典型是整段乱码），丢掉比把解释当正文好。
                dropped_segments += 1
                continue
            optimized_segment = await self._guard_segment_language(
                system_prompt,
                source_segment,
                optimized_segment,
                segment_label,
            )
            if transcript_type == "dialogue":
                optimized_segment = await self._ensure_dialogue_paragraphs(
                    optimized_segment,
                    segment_label,
                )
            optimized_segments.append(optimized_segment)

        if not optimized_segments:
            raise LLMOutputUnusableError(
                f"LLM produced no usable body for any of the {len(source_segments)} "
                f"segment(s) (dropped={dropped_segments}); "
                "every segment came back as an explanation about the transcript"
            )
        if dropped_segments:
            logger.warning(
                "Dropped %s/%s segment(s) whose output only described the transcript",
                dropped_segments,
                len(source_segments),
            )
        optimized_text = "\n\n".join(optimized_segments)
        logger.info(
            f"Text optimization completed, type={transcript_type}, input_len={len(raw_text)}, "
            f"output_len={len(optimized_text)}, semantic_segments={len(source_segments)}"
        )
        return optimized_text

    async def generate_title(self, text: str) -> str:
        """
        根据转写文本生成智能标题

        标题语言跟随原文：英文转写出英文标题，日文/韩文同理。判定成 mixed 或判不出来时
        仍出中文标题——中文技术转写里夹满英文术语会被判成 mixed，而这类文档的用户
        期待的就是中文标题，不能让两三个英文标识符把标题语言拽走。

        Args:
            text: 原始转写文本

        Returns:
            与原文同语言的摘要标题
        """
        if not text.strip():
            return ""

        source_script = detect_script(text)
        system_prompt = self._title_system_prompt(source_script)

        result = await self._chat_completion(system_prompt, text)
        title = result.content.strip().strip('"\'').strip()
        title = self._truncate_title(title, source_script)
        logger.info(
            "Smart title generated: '%s', input_len=%s, language=%s",
            title,
            len(text),
            source_script,
        )
        return title

    @staticmethod
    def _title_system_prompt(source_script: Optional[str]) -> str:
        """按原文语言拼标题提示词。只有判得准的语言才跟随，其余一律中文。"""
        if source_script == "en":
            return (
                "You write concise titles. Read the speech transcript below and produce one "
                "short English title that captures its core topic.\n"
                "Rules:\n"
                "1. At most 12 words\n"
                "2. Highlight the core subject, not the recording itself\n"
                "3. No quotation marks or wrapping punctuation\n"
                "4. Output the title only, with no preamble or explanation\n"
                "5. Write it in English, in the transcript's own language. Never translate "
                "into Chinese."
            )
        if source_script == "ja":
            return (
                "你是一个标题生成助手。请根据以下语音转写文本，生成一段简洁的日文标题，"
                "概括文本的核心主题。要求：\n"
                "1. 标题不超过30个字\n"
                "2. 突出文本的核心内容或主题\n"
                "3. 不要使用引号或其他标点包裹\n"
                "4. 直接输出标题，不要加任何说明或前缀\n"
                "5. 必须用日文输出，与原文语言一致，不要翻译成中文"
            )
        if source_script == "ko":
            return (
                "你是一个标题生成助手。请根据以下语音转写文本，生成一段简洁的韩文标题，"
                "概括文本的核心主题。要求：\n"
                "1. 标题不超过30个字\n"
                "2. 突出文本的核心内容或主题\n"
                "3. 不要使用引号或其他标点包裹\n"
                "4. 直接输出标题，不要加任何说明或前缀\n"
                "5. 必须用韩文输出，与原文语言一致，不要翻译成中文"
            )
        return (
            "你是一个标题生成助手。请根据以下语音转写文本，生成一段简洁的中文标题，"
            "概括文本的核心主题。要求：\n"
            "1. 标题不超过30个字\n"
            "2. 突出文本的核心内容或主题\n"
            "3. 不要使用引号或其他标点包裹\n"
            "4. 直接输出标题，不要加任何说明或前缀"
        )

    @staticmethod
    def _truncate_title(title: str, source_script: Optional[str]) -> str:
        """超长保护。英文按单词边界裁，避免把标题截成半个单词。"""
        limit = 120 if source_script == "en" else 50
        if len(title) <= limit:
            return title
        title = title[:limit].rstrip()
        if source_script == "en" and " " in title:
            title = title.rsplit(" ", 1)[0].rstrip(" ,;:-")
        return title
