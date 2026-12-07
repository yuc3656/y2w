"""文本语言一致性闸门（离线，不调模型、不要网络）。

守的是这条用户反馈："翻译纯英文的文本，优化文本里一段中文一段英文，能保持语言一致吗"。

根因：优化用的系统提示词是中文写的，而它从来没约束过输出语言。纯英文转写走进去，
模型会时好时坏地把某些段落"顺手"译成中文，于是同一篇正文两种语言。

修复分两层，这个脚本对两层都做回归：
1. 提示词层 —— 静态检查 `optimize_text()` 的提示词里带着语言规则，分段指令带着语言要求，
   对话格式校正那一路也禁止翻译；
2. 复核层 —— `_guard_segment_language()` 在输出回来后本地判一次语言，跑偏就重做一次。
   这里用桩替换 `_optimize_segment`，断言「正常不重做、跑偏才重做、重做失败不炸」三条路径。

用法：
    cd backend && python -m app.scripts.check_language
"""

import asyncio
import inspect
import logging
import re
import sys
from pathlib import Path

from app.services import llm_service as llm_module
from app.services.language_service import (
    detect_script,
    foreign_script_ratio,
    is_language_drift,
    language_directive,
    script_counts,
)
from app.services.optimization_guard import looks_like_meta_comment

PASSED = 0
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED
    if condition:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILED.append(f"{name} :: {detail}" if detail else name)
        print(f"  FAIL  {name}" + (f"  <-- {detail}" if detail else ""))


# 典型英文技术转写：纯英文，带专有名词
EN_SAMPLE = (
    "So today we are going to talk about how the retrieval pipeline works in this project. "
    "The first stage splits the whole document into chunks of eight hundred characters, "
    "and each chunk overlaps with the previous one by one hundred and twenty characters. "
    "After that we send every chunk to the embedding model and store the vectors in Meilisearch. "
    "When a user searches, we merge the keyword score and the vector score together. "
    "The default semantic ratio is zero point seven, which you can change in the config file. "
    "If the embedding service is down, the pipeline falls back to keyword search only."
)

ZH_SAMPLE = (
    "今天我们来讲一下这个项目里的检索链路是怎么工作的。第一阶段会把整篇文档切成八百字的"
    "分块，每块和下块之间重叠一百二十个字。之后我们把每个分块送去编码成向量，存进 Meilisearch。"
    "用户搜索的时候，我们会把关键词得分和向量得分融合起来，默认的 semanticRatio 是 0.7，"
    "这个值可以在配置文件里改。如果向量服务挂了，整条链路会降级成纯关键词搜索。"
)

ZH_WITH_TERMS = (
    "今天我们来讲一下检索链路。第一阶段把文档切成 800 字的分块，然后调用 doubao-embedding "
    "编码成向量，存进 Meilisearch 的 _vectors.default 字段。注意 hybrid 模式下不要用 totalHits，"
    "那个值会变成全库命中，应该用 hybrid_candidates 取候选再分页。"
)

JA_SAMPLE = (
    "今日はこのプロジェクトの検索パイプラインについて説明します。最初の段階では、"
    "文書全体を八百文字のチャンクに分割します。それぞれのチャンクは前のチャンクと"
    "百二十文字だけ重複しています。その後、すべてのチャンクを埋め込みモデルに送ります。"
)

KO_SAMPLE = (
    "오늘은 이 프로젝트의 검색 파이프라인이 어떻게 동작하는지 설명하겠습니다. "
    "첫 번째 단계에서는 전체 문서를 팔백 자 단위의 청크로 나눕니다. "
    "그 다음 모든 청크를 임베딩 모델로 보내고 벡터를 저장합니다."
)

# 模型跑偏后的典型产物：前半英文、后半中文
DRIFTED_FROM_EN = (
    "So today we are going to talk about how the retrieval pipeline works in this project. "
    "今天我们先讲一下这个项目里的检索链路是怎么工作的。第一阶段会把整篇文档切成八百字的"
    "分块，每块之间重叠一百二十个字。之后把每个分块送去编码成向量，存进 Meilisearch 里面。"
)

# 真实案例（任务 y2w_3fcc5358796547c9 的 optimized.txt 原文）：模型拒绝加工乱码转写，
# 这段解释被当成正文存了下来
REAL_META_COMMENT_ZH = (
    "这段转写内容几乎全部是无意义的语气词、重复应答和零散音节，没有形成可辨识的完整语句、"
    "事实、观点或步骤，无法整理为忠实、自然、易读的正文。请提供包含有效语音内容的转写文本。"
)
META_COMMENT_EN = (
    "The transcript does not contain any meaningful content. "
    "Please upload audio that contains speech."
)


def check_detection() -> None:
    print("\n[1] 语言判定")
    check("纯英文样本判为 en", detect_script(EN_SAMPLE) == "en", str(detect_script(EN_SAMPLE)))
    check("纯中文样本判为 zh", detect_script(ZH_SAMPLE) == "zh", str(detect_script(ZH_SAMPLE)))
    check(
        "中文里夹英文术语不会被误判成英文（退到 mixed）",
        detect_script(ZH_WITH_TERMS) != "en",
        str(detect_script(ZH_WITH_TERMS)),
    )
    check(
        "术语密集的中文实测拉丁占比在 0.4~0.6 之间（阈值余量的依据）",
        0.4 <= foreign_script_ratio("zh", ZH_WITH_TERMS) <= 0.6,
        f"latin_ratio={foreign_script_ratio('zh', ZH_WITH_TERMS):.2f}",
    )
    check("日文样本判为 ja", detect_script(JA_SAMPLE) == "ja", str(detect_script(JA_SAMPLE)))
    check("韩文样本判为 ko", detect_script(KO_SAMPLE) == "ko", str(detect_script(KO_SAMPLE)))
    check("短句判不出来（返回 None）", detect_script("ok, let's start.") is None)
    check("纯数字无字母返回 None", detect_script("123 456 789 000 111 222 333") is None)
    check("空串返回 None", detect_script("") is None)


def check_drift() -> None:
    print("\n[2] 跑偏检测")
    check(
        "英文原文 + 中英混排输出 = 跑偏",
        is_language_drift("en", DRIFTED_FROM_EN),
        f"foreign_ratio={foreign_script_ratio('en', DRIFTED_FROM_EN):.2f}",
    )
    check("英文原文 + 纯英文输出 = 正常", not is_language_drift("en", EN_SAMPLE))
    check(
        "英文原文里保留几个中文人名/术语不算跑偏",
        not is_language_drift(
            "en",
            EN_SAMPLE + " The maintainer 陈老师 reviews every pull request before merge. "
            "Thanks to 小鲸鱼 for the launcher idea. We ship on Friday. "
            "The remaining text here is entirely in English as it should be.",
        ),
        f"foreign_ratio="
        f"{foreign_script_ratio('en', EN_SAMPLE + ' 陈老师 小鲸鱼 '):.2f}",
    )
    check(
        "中文原文夹英文术语 = 正常（技术内容常态，不该重试）",
        not is_language_drift("zh", ZH_WITH_TERMS),
        f"latin_ratio={foreign_script_ratio('zh', ZH_WITH_TERMS):.2f}",
    )
    check(
        "中文原文被整篇译成英文 = 跑偏",
        is_language_drift("zh", EN_SAMPLE),
        f"latin_ratio={foreign_script_ratio('zh', EN_SAMPLE):.2f}",
    )
    check(
        "mixed 不判跑偏（双语材料各段保持原样）",
        not is_language_drift("mixed", DRIFTED_FROM_EN),
    )
    check("原文判定不出来时永不跑偏", not is_language_drift(None, EN_SAMPLE))

    counts = script_counts(ZH_SAMPLE)
    check(
        "字符计数自洽（中文样本以汉字为主）",
        counts["cjk"] > counts["latin"],
        str(counts),
    )


def check_directive() -> None:
    print("\n[3] 提示词语言指令")
    check("英文指令点名英文", "英文" in language_directive("en"))
    check("中文指令点名中文", "中文" in language_directive("zh"))
    check("判定不出语言时要求沿用原文", "原文" in language_directive(None))
    check("mixed 走中性指令，不指定单语", language_directive("mixed") == language_directive(None))
    check(
        "指令里明确写了不许翻译",
        "不要翻译" in language_directive(None) or "不要翻译" in language_directive("en"),
    )


def check_prompt_wiring() -> None:
    print("\n[4] 提示词层接入（静态）")
    source = inspect.getsource(llm_module)
    optimize_source = inspect.getsource(llm_module.LLMTextService.optimize_text)

    check("optimize_text 里做了语言判定", "detect_script(raw_text)" in optimize_source)
    check(
        "语言规则标明最高优先级",
        "语言规则（最高优先级" in optimize_source,
        "提示词里没有优先级最高的语言规则",
    )
    check(
        "规则里点名「不要翻译」",
        "不要翻译" in optimize_source,
        "缺少禁止翻译的约束",
    )
    check(
        "规则里保护专有名词不被翻译",
        "专有名词" in optimize_source and "原文写法" in optimize_source,
    )
    check("每段落都过一遍语言复核", "_guard_segment_language(" in optimize_source)
    check(
        "每段落都过一遍拒绝回复检测",
        "_guard_meta_comment(" in optimize_source,
        "optimize_text 没有拦住"
        "「模型只回一句解释」的输出",
    )
    check(
        "拒绝回复且重试无效的段落被丢弃，而不是当正文",
        "continue" in optimize_source and "dropped_segments" in optimize_source,
    )
    check(
        "所有段落都没有正文时抛错，不产出 optimized.txt",
        "raise LLMOutputUnusableError(" in optimize_source,
        "没有抛 LLMOutputUnusableError，解释会被存成结果",
    )
    check(
        "标题按原文语言选提示词",
        source.count("_title_system_prompt(") == 2,
        f"出现 {source.count('_title_system_prompt(')} 处（应为定义 + 调用各一处）",
    )
    title_source = inspect.getsource(llm_module.LLMTextService._title_system_prompt)
    check("英文转写作英文标题要求", "English" in title_source and "Never translate" in title_source)
    check(
        "判不准的语言（含 mixed）仍出中文标题",
        "中文标题" in title_source,
        "缺少中文兜底，中文技术转写会丢标题",
    )
    check(
        "分段指令要求保持原文语言",
        "保持原文语言" in inspect.getsource(llm_module.LLMTextService._optimize_segment),
        "_optimize_segment 的 instruction 里没有语言要求",
    )
    check(
        "对话格式校正那一路也禁止翻译",
        "翻译" in inspect.getsource(
            llm_module.LLMTextService._ensure_dialogue_paragraphs
        ),
        "格式校正提示词可能把正文翻译掉",
    )
    check(
        "复核重做最多一次（不是循环）",
        source.count("await self._optimize_segment(") == 3,
        f"实际出现 {source.count('await self._optimize_segment(')} 处，"
        "应为 主调用 / 语言重做 / 正文重做 各一处，多于 3 处说明加了重试循环",
    )


def check_meta_comment_detector() -> None:
    print("\n[6] 拒绝回复检测（离线）")

    # 应命中：模型在讲原文，而不是原文整理后的正文
    check("真实案例（85 字中文解释）被判为拒绝回复", looks_like_meta_comment(REAL_META_COMMENT_ZH))
    check("英文拒绝被识别", looks_like_meta_comment(META_COMMENT_EN))
    check(
        "没指代材料但措辞明确（极短）也识别",
        looks_like_meta_comment("无法整理为通顺的正文，请提供包含有效语音内容的音频。"),
    )

    # 不应命中：这些都是正常正文，误报会让用户白丢一次重试、甚至丢掉优化文本
    zh_body = (
        "大家好，欢迎各位同学来到探哥直播圈。今天晚上我们做一场闭门直播，主要讲三个部分："
        "第一是分段策略，第二是向量化，第三是融合排序。我们先从分段策略说起。"
    )
    check("正常短正文（直播压缩后的产物）不误报", not looks_like_meta_comment(zh_body))
    check(
        "长正文里提到「原文里」不误报",
        not looks_like_meta_comment(
            "今天我们讲一下这个项目的检索链路。原文里有三个步骤，第一步是分段，"
            "第二步是向量化，第三步是融合排序。" * 12
        ),
    )
    check(
        "技术播客里「无法整理这些文件」不误报",
        not looks_like_meta_comment(
            "如果目录权限不对，无法整理这些文件，程序会直接报错退出。先检查 owner，再检查 umask。"
        ),
    )
    check(
        "短技术支持话术「请提供订单号」不误报",
        not looks_like_meta_comment("请提供一下您的订单号，我来帮您查一下物流状态。"),
    )
    check(
        "「Sorry, let me repeat that」不误报",
        not looks_like_meta_comment(
            "Sorry, let me repeat that. The deadline moves to Friday and the review happens next week."
        ),
    )
    check(
        "正文提到 the transcript 不误报",
        not looks_like_meta_comment(
            "The transcript is attached to the email you received yesterday, "
            "so check your inbox before the meeting starts."
        ),
    )
    check("长英文正文不误报", not looks_like_meta_comment(EN_SAMPLE))
    check("空串不误报", not looks_like_meta_comment(""))


class _FullStub(llm_module.LLMTextService):
    """跑完整的 optimize_text 流程，只把三个外部依赖换成队列，不碰网络。"""

    def __init__(self, outputs: list):
        super().__init__()
        self.outputs = outputs
        self.stub_calls = 0
        self.split_retry_flags: list = []

    async def detect_transcript_type(self, raw_text: str) -> str:
        return "explanation"

    def _split_at_semantic_boundaries(self, text: str, target: int) -> list:
        return self.source_segments

    def set_segments(self, segments: list) -> None:
        self.source_segments = segments

    async def _optimize_segment(
        self, system_prompt, text, segment_label, split_depth=0, allow_split_retry=True
    ):
        self.stub_calls += 1
        self.split_retry_flags.append(allow_split_retry)
        item = self.outputs.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _run_optimize(stub: _FullStub, segments: list):
    stub.set_segments(segments)
    return asyncio.run(stub.optimize_text("原文" * 400))


def check_segment_dropping() -> None:
    print("\n[7] 段级处理（桩，跑完整 optimize_text）")

    llm_logger = logging.getLogger("app.services.llm_service")
    previous_level = llm_logger.level
    llm_logger.setLevel(logging.CRITICAL)
    try:
        _run_segment_cases()
        _run_truncation_budget_cases()
    finally:
        llm_logger.setLevel(previous_level)


class _AlwaysTruncated(llm_module.LLMTextService):
    """每次都返回 finish_reason=length，模拟模型膨胀/退化。"""

    def __init__(self):
        super().__init__()
        self.calls = 0

    async def _chat_completion(self, system_prompt, user_prompt):
        self.calls += 1
        return llm_module.ChatCompletionResult(
            content="yeah. " * 100,
            finish_reason="length",
            prompt_tokens=100,
            completion_tokens=8192,
        )


def _run_truncation_budget_cases() -> None:
    # 退化输入（每层都截断）不能让递归拆分扇出成上百次请求
    stub = _AlwaysTruncated()
    long_text = "这是一段很长的正文内容，用来验证截断重试预算。" * 800  # 约 2 万字，能继续拆分
    try:
        asyncio.run(
            stub._edit_whole_text("PROMPT", long_text, "第 1/1 个语义段", "指令，", "tag", "optimization")
        )
        check("每层都截断时最终抛 LLMCompletionTruncatedError", False, "居然返回了结果")
    except llm_module.LLMCompletionTruncatedError:
        check("每层都截断时最终抛 LLMCompletionTruncatedError", True)
    check(
        "截断重试的请求数被预算卡住",
        2 <= stub.calls <= llm_module.MAX_REQUESTS_PER_SEGMENT,
        f"calls={stub.calls}, 预算={llm_module.MAX_REQUESTS_PER_SEGMENT}",
    )


def _run_segment_cases() -> None:
    # ① 正常正文 → 原样通过，不重试
    stub = _FullStub([EN_SAMPLE])
    result = _run_optimize(stub, [EN_SAMPLE])
    check("正常正文不触发任何重做", stub.stub_calls == 1 and result == EN_SAMPLE, f"calls={stub.stub_calls}")

    # ② 首版是解释、重试给正文 → 用重试结果
    stub = _FullStub([REAL_META_COMMENT_ZH, EN_SAMPLE])
    result = _run_optimize(stub, [EN_SAMPLE])
    check("解释性回复触发一次重做", stub.stub_calls == 2, f"calls={stub.stub_calls}")
    check("重做拿到正文时采用重做结果", result == EN_SAMPLE)
    check(
        "正文重做只给一次机会（不参与截断递归拆分）",
        stub.split_retry_flags == [True, False],
        f"flags={stub.split_retry_flags}",
    )

    # ③ 全段都是解释 → 抛 LLMOutputUnusableError，不产出解释文本
    stub = _FullStub([REAL_META_COMMENT_ZH, REAL_META_COMMENT_ZH])
    try:
        result = _run_optimize(stub, [EN_SAMPLE])
        check("全部段落都是解释时抛错", False, f"返回了 {result[:40]!r}")
    except llm_module.LLMOutputUnusableError:
        check("全部段落都是解释时抛错", True)

    # ④ 部分段落是解释 → 丢掉坏段、保留好段，不整篇失败
    stub = _FullStub([REAL_META_COMMENT_ZH, REAL_META_COMMENT_ZH, ZH_SAMPLE])
    result = _run_optimize(stub, [EN_SAMPLE, ZH_SAMPLE])
    check("部分段落是解释时只丢坏段", result == ZH_SAMPLE, f"实际 {result[:40]!r}")
    check("坏段被丢弃后好段仍在", stub.stub_calls == 3, f"calls={stub.stub_calls}")

    # ⑤ 重做本身失败 → 丢该段，不把异常抛给任务
    stub = _FullStub([REAL_META_COMMENT_ZH, RuntimeError("boom")] + [EN_SAMPLE])
    result = _run_optimize(stub, [ZH_SAMPLE, EN_SAMPLE])
    check("正文重做失败时丢段而不是整篇失败", result == EN_SAMPLE, f"实际 {result[:40]!r}")


class _StubService:
    """只用 `_guard_segment_language` 的逻辑，不碰网络的替身。"""

    _guard_segment_language = llm_module.LLMTextService._guard_segment_language

    def __init__(self, retry_outputs: list):
        self.retry_outputs = retry_outputs
        self.calls = 0

    async def _optimize_segment(
        self, system_prompt, text, segment_label, split_depth=0, allow_split_retry=True
    ):
        self.calls += 1
        result = self.retry_outputs.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def check_guard_behaviour() -> None:
    print("\n[5] 复核行为（桩）")
    guard = _StubService._guard_segment_language

    # 这一段故意制造"跑偏"和"重做失败"，warning 日志会把闸门输出淹掉，先在本地静音。
    llm_logger = logging.getLogger("app.services.llm_service")
    previous_level = llm_logger.level
    llm_logger.setLevel(logging.CRITICAL)
    try:
        _run_guard_cases(guard)
    finally:
        llm_logger.setLevel(previous_level)


def _run_guard_cases(guard) -> None:
    # ① 没跑偏 → 不重做
    stub = _StubService([])
    result = asyncio.run(guard(stub, "PROMPT", EN_SAMPLE, EN_SAMPLE, "段 1"))
    check("输出语言一致时不发起重做", stub.calls == 0 and result == EN_SAMPLE)

    # ② 跑偏 → 重做一次，返回重做结果
    stub = _StubService([EN_SAMPLE])
    result = asyncio.run(guard(stub, "PROMPT", EN_SAMPLE, DRIFTED_FROM_EN, "段 2"))
    check("跑偏时恰好重做一次", stub.calls == 1, f"calls={stub.calls}")
    check("返回的是重做后的英文输出", result == EN_SAMPLE)

    # ③ 重做又跑偏 → 保留重做结果，不无限重试
    stub = _StubService([DRIFTED_FROM_EN])
    result = asyncio.run(guard(stub, "PROMPT", EN_SAMPLE, DRIFTED_FROM_EN, "段 3"))
    check("重做仍跑偏时不再重试", stub.calls == 1, f"calls={stub.calls}")
    check("重做仍跑偏时仍返回正文而不是抛错", result == DRIFTED_FROM_EN)

    # ④ 重做炸了 → 退回第一版，绝不把异常抛给任务
    stub = _StubService([RuntimeError("boom")])
    result = asyncio.run(guard(stub, "PROMPT", EN_SAMPLE, DRIFTED_FROM_EN, "段 4"))
    check("重做抛异常时退回第一版输出", result == DRIFTED_FROM_EN)
    check("重做抛异常不会中断任务", stub.calls == 1)

    # ⑤ 中文原文夹英文术语 → 不重做（避免白烧 token）
    stub = _StubService([])
    result = asyncio.run(guard(stub, "PROMPT", ZH_WITH_TERMS, ZH_WITH_TERMS, "段 5"))
    check("中文夹术语不触发重做", stub.calls == 0)


def _impl_path() -> str:
    try:
        return str(Path(llm_module.__file__).relative_to(Path.cwd().parent))
    except ValueError:
        return str(llm_module.__file__)


# ---------------------------------------------------------------------------
# 真调模型（--live）：本地判定只能证明"闸门逻辑对"，证明不了"模型这次不跑偏"
# ---------------------------------------------------------------------------

_LIVE_EN = """\
today we are going to look at the retrieval pipeline. so the first thing that happens
is we split the document into chunks. um each chunk is eight hundred characters and it
overlaps with the previous one by one hundred and twenty characters. and then, yeah, we
send every chunk to the embedding model. the embeddings are stored inside meilisearch
under the default vector field. when a user runs a search we merge two scores together,
the keyword score and the vector score. the semantic ratio defaults to zero point seven.
you can change it in the config file if you want. one important thing: if the embedding
service is down or the api key is missing, the pipeline degrades to keyword search only,
and the search still works, it just loses the semantic part. so the user never sees an
error page. that is the whole point of the fallback. we measured it last month and the
degraded path answered about ninety five percent of the queries acceptably. okay so that
is the retrieval pipeline in a nutshell. next we will talk about chunk overlap tuning.
"""

_LIVE_ZH = """\
今天我们来讲一下这个项目的检索链路。首先是分段，我们把整篇文档切成八百字的分块，
每块和前面的分块重叠一百二十个字。然后每个分块都会送去做向量化，向量存在 meilisearch
的默认向量字段里。用户搜索的时候我们会把关键词得分和向量得分融合，semantic ratio 默认
是 0.7，可以在配置文件里改。有一点很重要，如果向量服务挂了或者 api key 没配，整条链路会
降级成纯关键词搜索，搜索还是能用的，只是丢了语义那一半，所以用户永远不会看到报错页面。
这就是降级的意义。上个月我们统计过，降级路径大概能顶住百分之九十五的查询。
"""


async def _live_optimize(sample: str, label: str) -> tuple[str, str | None]:
    service = llm_module.LLMTextService()
    output = await service.optimize_text(sample)
    return output, detect_script(output)


# 全是语气词与零散音节的转写：模型很可能改口"讲道理"，这里必须不把解释当正文
_LIVE_GARBAGE = (
    "Yeah. Yeah. The. すご。 Yeah. Yeah. . 为说。 . Yeah. . Yeah. The. Yeah。 . I. . . なだ。 对。 "
    "Yeah. Yeah。 Yeah.。 嗯的。 我在。 Okay。 Okay. 。 Yes。 Yeah。 Yeah。 好。 Okay。 Yeah. 什。 "
    "ま。 Okay。 . The. . The. Yeah. Yeah。 Yeah. 。 Yeah.。 没有。 Yeah. いかな。 Okay. Okay. Yeah. "
    "Yeah. Yeah。 Yeah. 。 あ。 Yeah. 没。 Yeah。 そ。 。 Yeah。 Okay. Yeah. Yeah。 Yeah. The. "
) * 3


async def _live_title(sample: str) -> str:
    return await llm_module.LLMTextService().generate_title(sample)


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z][A-Za-z'-]*", text))


def check_live() -> None:
    print("\n[8] 真调模型（--live）")
    service_available = bool(llm_module.settings.llm.get_provider_config(None).api_key)
    if not service_available:
        check("LLM 已配置（没有 api_key 无法真调）", False, "config.yaml 里缺 api_key")
        return

    # ① 纯英文转写 → 优化文本必须还是英文
    try:
        en_output, en_script = asyncio.run(_live_optimize(_LIVE_EN, "英文"))
    except Exception as exc:  # noqa: BLE001 - 闸门要把真实失败原因打出来
        check("英文转写优化成功", False, f"{type(exc).__name__}: {exc}")
        return

    en_ratio = foreign_script_ratio("en", en_output)
    print(f"      英文产出 {len(en_output)} 字，判定={en_script}，非拉丁占比={en_ratio:.2f}")
    check("英文原文化化后仍判为英文", en_script == "en", f"判定={en_script}")
    check("英文原文产出里中日韩字符 <15%", en_ratio < 0.15, f"实际 {en_ratio:.2f}")
    check(
        "英文产出里没有成句中文",
        not re.search(r"[\u4e00-\u9fff]{6,}", en_output),
        "出现了连续 6 个以上汉字",
    )
    check(
        "英文产出没有丢内容（长度不少于原文 55%）",
        len(en_output) >= 0.55 * len(_LIVE_EN),
        f"原文 {len(_LIVE_EN)} → 产出 {len(en_output)}",
    )

    # ② 中文转写 → 不能因为加了英文规则就翻成英文
    try:
        zh_output, zh_script = asyncio.run(_live_optimize(_LIVE_ZH, "中文"))
    except Exception as exc:  # noqa: BLE001
        check("中文转写优化成功", False, f"{type(exc).__name__}: {exc}")
        return

    zh_ratio = foreign_script_ratio("zh", zh_output)
    print(f"      中文产出 {len(zh_output)} 字，判定={zh_script}，拉丁占比={zh_ratio:.2f}")
    check("中文原文化化后仍判为中文", zh_script == "zh", f"判定={zh_script}")
    check("中文原文产出里拉丁字母 <65%", zh_ratio < 0.65, f"实际 {zh_ratio:.2f}")
    check(
        "中文产出没有被译成英文",
        len(re.findall(r"[\u4e00-\u9fff]", zh_output)) >= 60,
        f"汉字数={len(re.findall(r'[一-鿿]', zh_output))}",
    )
    check(
        "中文产出没有丢内容（长度不少于原文 55%）",
        len(zh_output) >= 0.55 * len(_LIVE_ZH),
        f"原文 {len(_LIVE_ZH)} → 产出 {len(zh_output)}",
    )

    # ③ 标题跟随原文语言
    try:
        en_title = asyncio.run(_live_title(_LIVE_EN))
        zh_title = asyncio.run(_live_title(_LIVE_ZH))
    except Exception as exc:  # noqa: BLE001
        check("标题生成成功", False, f"{type(exc).__name__}: {exc}")
        return

    print(f"      英文标题: {en_title!r}")
    print(f"      中文标题: {zh_title!r}")
    check(
        "英文转写给英文标题（无汉字）",
        not re.search(r"[\u4e00-\u9fff]", en_title),
        f"标题里出现了汉字: {en_title!r}",
    )
    check("英文标题至少两个词", _word_count(en_title) >= 2, f"{en_title!r}")
    check("英文标题不太长（<=120 字符）", len(en_title) <= 120, f"长度 {len(en_title)}")
    check(
        "中文转写仍给中文标题",
        len(re.findall(r"[\u4e00-\u9fff]", zh_title)) >= 4,
        f"标题里汉字太少: {zh_title!r}",
    )

    # ④ 乱码转写 → 要么抛 LLMOutputUnusableError，要么给出不含解释的正文；绝不能存解释
    try:
        garbage_output, _ = asyncio.run(_live_optimize(_LIVE_GARBAGE, "乱码"))
        print(f"      乱码产出 {len(garbage_output)} 字: {garbage_output[:60]!r}")
        check(
            "乱码转写不产出「解释原文」式的正文",
            not looks_like_meta_comment(garbage_output),
            f"存下来的是一句解释: {garbage_output[:60]!r}",
        )
    except llm_module.LLMOutputUnusableError:
        print("      乱码产出：抛 LLMOutputUnusableError（不产出 optimized.txt）")
        check("乱码转写不产出「解释原文」式的正文", True)
    except Exception as exc:  # noqa: BLE001
        check("乱码转写处理不崩", False, f"{type(exc).__name__}: {exc}")


def main() -> int:
    print("文本语言一致性闸门")
    print(f"实现文件: {_impl_path()}")
    check_detection()
    check_drift()
    check_directive()
    check_prompt_wiring()
    check_guard_behaviour()
    check_meta_comment_detector()
    check_segment_dropping()
    if "--live" in sys.argv:
        check_live()
    else:
        print("\n[8] 真调模型：跳过（加 --live 才跑，会消耗 token）")

    print(f"\n通过 {PASSED} 项，失败 {len(FAILED)} 项")
    if FAILED:
        print("\n失败明细：")
        for item in FAILED:
            print(f"  - {item}")
        return 1
    print("语言一致性闸门全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
