"""文本主要语言的粗判与「跑偏」检测。

**为什么需要它**：优化文本用的是一套中文系统提示词，而提示词里从来没有约束过输出语言。
纯英文的转写走进去，模型会时好时坏地把部分段落"顺手"译成中文，于是出现一段中文一段英文。
提示词里加规则是第一道闸，这里提供第二道：输出回来后判一次语言，跑偏了就重来一次。

判定只靠**字符占比**，不调模型、不引入依赖。三档判定是这套东西的关键：

- 拉丁字母占到六成才叫英文，汉字/假名/谚文占到六成才叫中文（日文/韩文），
  中间那一段一律返回 `mixed`。**这个余量不是保守，是必需**：中文技术转写里夹
  `doubao-embedding` / `Meilisearch` / `_vectors.default` 这类标识符很常见，实测一段
  术语密集的中文能到 52% 拉丁字母——按"谁多算谁"就会把它判成英文，然后要求模型
  "全程英文"，正好制造出这个模块想消灭的那种错乱。
- 判成 `mixed` 时给出的是中性指令（"沿用原文语言，不要翻译"），不强行指定某一种语言。
  真·双语材料（英文访谈里成段引中文）本来就该各段保持原样，硬指定语言反而会作恶。
- 样本短于 30 个字母时返回 `None`：短句的比例没意义，误判比不判更糟。

纯函数，没有 IO，可以直接写断言测（见 app/scripts/check_language.py）。
"""

import re

# 汉字（含扩展 A）、日文假名、韩文谚文、拉丁字母
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
_LATIN_RE = re.compile(r"[A-Za-z]")

# 样本少于此数就放弃判断：短句的比例会剧烈波动
_MIN_LETTERS = 30

# 判成某一种语言所需的最低占比。中间地带一律算 mixed。
_DOMINANT_RATIO = 0.6

# 假名占到这个比例才算日文（纯汉字的日文材料会被判成中文，这没关系——
# 那种情况下"保持中文"与"保持日文"对输出的实际要求几乎一致）
_KANA_RATIO_FOR_JA = 0.08

_LABELS = {"zh": "中文", "en": "英文", "ja": "日文", "ko": "韩文"}

_NEUTRAL_DIRECTIVE = (
    "输出语言必须与原文完全一致：原文是什么语言就用什么语言，不要翻译、不要换语言。"
)


def script_counts(text: str) -> dict[str, int]:
    """各类书写系统的字符计数。"""
    text = text or ""
    return {
        "cjk": len(_CJK_RE.findall(text)),
        "kana": len(_KANA_RE.findall(text)),
        "hangul": len(_HANGUL_RE.findall(text)),
        "latin": len(_LATIN_RE.findall(text)),
    }


def letters_total(counts: dict[str, int]) -> int:
    return counts["cjk"] + counts["kana"] + counts["hangul"] + counts["latin"]


def detect_script(text: str) -> str | None:
    """判断主要书写系统：`zh` / `en` / `ja` / `ko` / `mixed`；判断不了返回 None。"""
    counts = script_counts(text)
    total = letters_total(counts)
    if total < _MIN_LETTERS:
        return None

    cjk_like = counts["cjk"] + counts["kana"] + counts["hangul"]
    if counts["kana"] >= max(3, _KANA_RATIO_FOR_JA * total) and cjk_like > counts["latin"]:
        return "ja"
    if counts["hangul"] > counts["latin"]:
        return "ko"
    if counts["latin"] / total >= _DOMINANT_RATIO:
        return "en"
    if cjk_like / total >= _DOMINANT_RATIO:
        return "zh"
    # 两侧都没有压倒优势：中英混排、术语密集的中文、真实双语材料都落在这里。
    # 不给单语指令，走中性要求。
    return "mixed"


def language_label(script: str | None) -> str:
    return _LABELS.get(script or "", "原文语言")


def language_directive(script: str | None) -> str:
    """拼一句可以直接放进提示词的语言要求。判定不出（含 mixed）时给中性要求。"""
    if script not in _LABELS:
        return _NEUTRAL_DIRECTIVE
    name = _LABELS[script]
    return f"原文主要语言是{name}，输出必须**全程使用{name}**，一句都不要翻成其他语言。"


def is_language_drift(source_script: str | None, output: str) -> bool:
    """输出是否明显跑到了另一种语言。只在原文语言判定明确时才判。

    阈值按方向分开定，因为两侧的正常混排程度不一样：

    - 原文英文 → 输出里只要混进 15% 以上中日韩字符就算跑偏。英文正文里出现成句中文，
      几乎只可能是模型自己译的，用户就是这么撞见的。
    - 原文中文 → 输出里拉丁字母要到 65% 才算跑偏。中文技术内容本来就夹满 API、SGLang、
      `get_my_quota` 这类英文词（实测术语密集的段落能到 52%），阈值定低了会天天误报、
      白烧一次重试；而"整篇被译成英文"的拉丁字母占比在 95% 上下，隔得很远。
    """
    if source_script not in ("en", "zh", "ja", "ko"):
        return False
    counts = script_counts(output)
    total = letters_total(counts)
    if total < _MIN_LETTERS:
        return False

    foreign = counts["cjk"] + counts["kana"] + counts["hangul"]
    if source_script == "en":
        return foreign / total >= 0.15
    return counts["latin"] / total >= 0.65


def foreign_script_ratio(source_script: str | None, output: str) -> float:
    """给日志用：输出里"不属于原文语言"的字符占比。"""
    counts = script_counts(output)
    total = letters_total(counts)
    if not total:
        return 0.0
    if source_script == "en":
        return (counts["cjk"] + counts["kana"] + counts["hangul"]) / total
    return counts["latin"] / total
