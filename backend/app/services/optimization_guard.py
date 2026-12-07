"""识别模型"评价原文"式的回复，避免它被当成优化结果。

**为什么需要它**：优化文本的调用方把模型返回的任意字符串都当正文。可当整段转写都是
乱码、语气词、零散音节时，模型会改口讲道理——真实案例（`y2w_3fcc5358796547c9`，
7057 字全是 "Yeah. Yeah. The. すご。"）的 optimized.txt 内容是：

    这段转写内容几乎全部是无意义的语气词、重复应答和零散音节，没有形成可辨识的完整语句、
    事实、观点或步骤，无法整理为忠实、自然、易读的正文。请提供包含有效语音内容的转写文本。

于是用户在「优化文本」标签里看到的就是这句解释，导出的 Markdown 里也是它。

## 判据：两件事必须同时成立

- **指代材料本身**：开头 120 字里出现"这段转写 / 转写文本 / 原文内容几乎 / the transcript"。
- **带拒绝或评判措辞**：全文出现"无法整理为…正文 / 没有形成…语句 / 请提供…音频 /
  does not contain any meaningful content"。

只满足前者的不能算：正文里顺着说话内容提到原文很常见（"原文里有三个步骤""the transcript
is attached to the email"），那是正常内容。**两个都满足才算**，且都限定在 ≤600 字的短输出里。

## 三条踩过的误报，别把这里的条件放松

1. `原文(中|里)` 曾作为"指代材料"的证据 → 一集讲检索链路的播客正文"原文里有三个步骤"
   被判成拒绝回复。指代的证据必须带评判色彩（原文内容**几乎全部**…），单纯"原文里"不行。
2. `无法整理` 曾单独算拒绝措辞 → "如果目录权限不对，无法整理这些文件" 被判成拒绝。
   现在要求动作对象是**文本**（`无法整理[^。，,]{0,12}(正文|文本|文章)`）。
3. `sorry` / `i cannot` 曾作为英文开头证据 → "Sorry, let me repeat that." 这种正常正文会被拦。
   现在只认后接生成动作的写法（`i cannot generate`），"抱歉"这类语气词完全不算证据。

## 为什么不能只看篇幅比例

长直播转写被合法压缩后也会远短于原文（实测 607,752 字的直播转写压成 11,368 字，仍然是
正常正文），按比例拦会大面积误伤。

纯函数，没有 IO。断言见 `app/scripts/check_language.py` 第 7、8 节。
"""

import re

# 正文不会被概括到这么短；超过这个长度就不做判定
_MAX_CHARS = 600

# 只有"没指代材料、但措辞很明确"的情况才按短篇幅判，避免误伤正文里的动作短语
_SHORT_CHARS = 200

# 只看开头这么多字：解释性回复一上来就把话头对准材料，正文不会
_HEAD_CHARS = 120

# 指代"这份材料本身"（含评判色彩，单纯"原文里"不算）
_MATERIAL_MARKERS = [
    r"(这段|该|此|上述|以上|本次)的?(转写|语音|录音|音频|文本|内容|素材)",
    r"(转写|语音|录音|音频)(文本|内容|结果)",
    r"原文(内容|文本|转写)?(几乎|基本|全部|都是|没有|不含|缺少|无法|并未)",
    r"\b(the|this|that)\s+(provided\s+|given\s+)?(transcript|audio|recording|subtitle)\b",
]

# 拒绝措辞：索取素材、声明无法加工、断言内容无意义
_REFUSAL_MARKERS = [
    r"无法(整理|优化|处理)(成|为)?[^。，,]{0,12}(正文|文本|文章)",
    r"没有(形成|包含|提供)[^。，,]{0,10}(正文|语句|内容|信息)",
    r"(请|需要)(先)?(提供|上传|补充)[^。，,]{0,12}(转写|语音|录音|音频|素材|有效内容)",
    r"(内容|文本|素材)(几乎|基本)(全部|都是|是)",
    r"\b(unable to|i (cannot|can't)) (generate|produce|extract|reformat|organize|summarize)\b",
    r"\b(does|did) not (contain|include) (any|enough) (meaningful |usable |intelligible )?"
    r"(speech|content|text|words)\b",
    r"\bplease (provide|upload|supply)\b",
    r"\bno (meaningful|usable|intelligible) content\b",
]

_MATERIAL_RE = re.compile("|".join(_MATERIAL_MARKERS), re.IGNORECASE)
_REFUSAL_RE = re.compile("|".join(_REFUSAL_MARKERS), re.IGNORECASE)


def looks_like_meta_comment(text: str) -> bool:
    """这段输出是不是在讲原文、而不是原文整理后的正文。"""
    body = (text or "").strip()
    if not body or len(body) > _MAX_CHARS:
        return False

    has_refusal = _REFUSAL_RE.search(body) is not None
    if not has_refusal:
        return False

    # 主判据：开头就把话头对准材料本身，且带着评判/拒绝的口气
    if _MATERIAL_RE.search(body[:_HEAD_CHARS]):
        return True

    # 兜底：没指代材料但措辞很明确（"请提供包含有效语音内容的转写文本"这种），只在极短输出里认
    return len(body) <= _SHORT_CHARS
