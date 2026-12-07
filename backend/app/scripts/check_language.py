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
        source.count("await self._optimize_segment(") == 2,
        f"实际出现 {source.count('await self._optimize_segment(')} 处，"
        "多于 2 处说明加了重试循环",
    )


class _StubService:
    """只用 `_guard_segment_language` 的逻辑，不碰网络的替身。"""

    _guard_segment_language = llm_module.LLMTextService._guard_segment_language

    def __init__(self, retry_outputs: list):
        self.retry_outputs = retry_outputs
        self.calls = 0

    async def _optimize_segment(self, system_prompt, text, segment_label, split_depth=0):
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


def check_live() -> None:
    print("\n[6] 真调模型（--live）")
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


def main() -> int:
    print("文本语言一致性闸门")
    print(f"实现文件: {_impl_path()}")
    check_detection()
    check_drift()
    check_directive()
    check_prompt_wiring()
    check_guard_behaviour()
    if "--live" in sys.argv:
        check_live()
    else:
        print("\n[6] 真调模型：跳过（加 --live 才跑，会消耗 token）")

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
