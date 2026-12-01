"""Embedding 模型自检脚本（新模型接入前的准入闸门）

用法：
    # 1) 先看账号里有哪些 embedding 模型（列在目录 ≠ 已开通，两边都要看）
    python -m app.scripts.check_embedding --list-models

    # 2) 对某个模型跑完整验收
    python -m app.scripts.check_embedding
    python -m app.scripts.check_embedding --model doubao-embedding-large-text-250515
    python -m app.scripts.check_embedding --model doubao-embedding-vision-251215 --endpoint multimodal

    # 一次性覆盖 API Key（避免把 key 写进文件）
    python -m app.scripts.check_embedding --model X --api-key ark-xxx

退出码：0 = 通过，1 = 不通过（可直接用于发布前拦截）。

为什么要跑这一套而不是"请求返回 200 就算通"：
    非 ASCII 文本被编码弄坏时，请求依然返回 200 和一个合法的 2048 维向量，
    但所有文本都会映射到几乎同一个方向，余弦相似度普遍 0.95+，相关文本反而
    不如无关文本得分高——检索结果全是噪音，而日志里看不到任何异常。

    实测踩过的坑：PowerShell 的 Invoke-RestMethod 用 `-Body <字符串>` 发中文
    时不会按 UTF-8 编码，中文会被破坏；必须 `-Body ([Text.Encoding]::UTF8.GetBytes($json))`。
    同一条中文文本在 PowerShell 里是 0.9418、在 Python 里是 0.3112。
    所以手工验证 embedding 时**一定用本脚本或 Python**，别用 PowerShell 的字符串 body。

    本脚本的「区分度答辩」就是专门抓这个的：在不知道正确答案会落在哪个绝对值
    区间的前提下，只要求"所有相关文本都高于所有无关文本"。
"""

import argparse
import math
import os
import sys

import httpx

DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"

# 区分度答辩：相关文本必须全部高于无关文本。
# 不用"单一正确答案必须排第一"——语义上并列相关的文本（如同义改写）会被误判成失败，
# 只要求两个集合完全分开，这是检索能否工作的最小充分条件。
PROBE_QUERY = "把会议录音转成文字的工具"
PROBE_RELEVANT = [
    "音视频转文字，支持上传文件与 B 站链接",
    "ASR 语音识别把音频转成文本片段",
]
PROBE_IRRELEVANT = [
    "红烧肉先焯水再小火慢炖两小时",
    "今天北京的天气不错",
    "Kubernetes 调度器如何选择节点",
]

# 各向异性探针：这两句语义无关，若相似度 > 0.8 说明向量空间有巨大共同分量
ANISO_A = "人工智能正在改变世界"
ANISO_B = "红烧肉的做法需要先焯水"

# 中文语义探针：这两句语义接近，相似度应显著高于 ANISO 对
NEAR_A = "如何把会议的录音自动整理成文字稿"
NEAR_B = "音视频转文字工具怎么选"


def _cfg(default, *env_names):
    """优先读 settings.embedding，回退到环境变量，最后回退默认值。"""
    try:
        from app.config import settings
        emb = getattr(settings, "embedding", None)
        if emb is not None:
            for name in env_names:
                value = getattr(emb, name, None)
                if value not in (None, ""):
                    return value
    except Exception:
        pass
    for env in ("Y2W_EMBEDDING_" + n.upper() for n in env_names):
        value = os.environ.get(env)
        if value:
            return value
    return default


def cosine(a, b):
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0 or nb == 0:
        raise ValueError("零向量，无法计算余弦")
    return dot / (math.sqrt(na) * math.sqrt(nb))


class EmbedClient:
    def __init__(self, base, api_key, model, endpoint):
        self.base = base.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.endpoint = endpoint  # "text" | "multimodal"
        self._client = httpx.Client(
            timeout=60.0,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            proxy=None,
        )

    def close(self):
        self._client.close()

    def embed(self, texts):
        """把若干条独立文本各自编码成向量，返回 (vectors, usage)。"""
        if self.endpoint == "text":
            resp = self._client.post(
                f"{self.base}/embeddings",
                json={"model": self.model, "input": list(texts)},
            )
            resp.raise_for_status()
            data = resp.json()
            vectors = [item["embedding"] for item in data["data"]]
            return vectors, data.get("usage") or {}

        # multimodal：input 是"一条多模态输入"的组成部分，一次请求只出一个向量
        vectors = []
        usage = {}
        for text in texts:
            resp = self._client.post(
                f"{self.base}/embeddings/multimodal",
                json={"model": self.model, "input": [{"type": "text", "text": text}]},
            )
            resp.raise_for_status()
            data = resp.json()
            vectors.append(data["data"]["embedding"])
            usage = data.get("usage") or usage
        return vectors, usage

    def call(self, method, path, **kwargs):
        return self._client.request(method, f"{self.base}{path}", **kwargs)


def list_models(client):
    """列出账号可用的 embedding 类模型。注意：出现在目录里 ≠ 已开通可调用。"""
    found, page = [], 1
    while page <= 10:
        resp = client.call("GET", "/models", params={"page_num": page, "page_size": 100})
        resp.raise_for_status()
        batch = resp.json().get("data") or []
        if not batch:
            break
        found.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    embedding_like = [
        m for m in found
        if "embedding" in (m.get("id") or "").lower()
        or "embedding" in (m.get("name") or "").lower()
        or "embedding" in (m.get("domain") or "").lower()
        or "embedding" in str(m.get("modalities", {}).get("output_modalities") or "")
    ]

    print(f"账号可用模型总数: {len(found)}")
    print(f"其中 embedding 类: {len(embedding_like)}")
    for m in embedding_like:
        modalities = m.get("modalities") or {}
        print(
            f"  id={m.get('id')}\n"
            f"     name={m.get('name')}  domain={m.get('domain') or '-'}\n"
            f"     input={modalities.get('input_modalities')}  output={modalities.get('output_modalities')}"
        )
    print("\n提示：domain 为 Embedding 的才是已开通可调用的；其余多半会返回 InvalidEndpointOrModel.NotFound。")
    return embedding_like


def main():
    parser = argparse.ArgumentParser(description="Embedding 模型自检")
    parser.add_argument("--model", default=_cfg("", "model"))
    parser.add_argument("--base", default=_cfg(DEFAULT_BASE, "api_base"))
    parser.add_argument("--api-key", default=_cfg("", "api_key"))
    parser.add_argument("--endpoint", choices=["text", "multimodal"],
                        default=_cfg("text", "endpoint"))
    parser.add_argument("--list-models", action="store_true", help="只列账号可用模型")
    args = parser.parse_args()

    if not args.api_key:
        print("[FAIL] 未提供 API Key（Y2W_EMBEDDING_API_KEY 或 --api-key）")
        return 1

    client = EmbedClient(args.base, args.api_key, args.model, args.endpoint)
    failures = []

    try:
        if args.list_models:
            list_models(client)
            return 0

        print(f"模型: {args.model}    endpoint: /embeddings{'/multimodal' if args.endpoint == 'multimodal' else ''}")
        print("-" * 64)

        # ① 基础可用性 + 维度
        vectors, usage = client.embed([NEAR_A])
        dim = len(vectors[0])
        print(f"[1/5] 调用成功  维度 dim = {dim}")
        print(f"      usage = {usage}")

        # ② 确定性：同一文本两次应当一致（实测同类模型有 ~5e-4 的抖动，属正常）
        again, _ = client.embed([NEAR_A])
        det = cosine(vectors[0], again[0])
        print(f"[2/5] 确定性 cos = {det:.6f}")
        if det < 0.995:
            failures.append(f"非确定性输出（cos={det:.4f} < 0.995），无法用于稳定索引")

        # ③ 区分度答辩：所有相关文本必须高于所有无关文本
        names = PROBE_RELEVANT + PROBE_IRRELEVANT
        ranked_vectors, _ = client.embed(names)
        query_vector, _ = client.embed([PROBE_QUERY])
        scored = sorted(
            ((cosine(query_vector[0], v), text) for v, text in zip(ranked_vectors, names)),
            reverse=True,
        )
        print(f"[3/5] 区分度答辩  query = 「{PROBE_QUERY}」")
        for score, text in scored:
            mark = "★" if text in PROBE_RELEVANT else " "
            print(f"      {score:.4f} {mark} {text}")
        worst_relevant = min(s for s, t in scored if t in PROBE_RELEVANT)
        best_irrelevant = max(s for s, t in scored if t in PROBE_IRRELEVANT)
        margin = worst_relevant - best_irrelevant
        print(f"      最低相关 {worst_relevant:.4f}  vs  最高无关 {best_irrelevant:.4f}  （间隔 {margin:+.4f}）")
        if margin <= 0:
            failures.append(
                f"相关与无关文本没有分开（最低相关 {worst_relevant:.4f} ≤ 最高无关 {best_irrelevant:.4f}），"
                "检索无法工作"
            )
        elif margin < 0.05:
            failures.append(f"相关与无关键词间隔过小（{margin:.4f} < 0.05），排序不可靠")

        # ④ 各向异性：无关文本对的相似度不应过高（这是文本被编码弄坏的典型症状）
        pairs, _ = client.embed([ANISO_A, ANISO_B, NEAR_B])
        aniso = cosine(pairs[0], pairs[1])
        near = cosine(vectors[0], pairs[2])
        print(f"[4/5] 近义对 cos(录音整理, 转文字工具) = {near:.4f}")
        print(f"      无关对 cos(AI, 红烧肉)           = {aniso:.4f}")
        if aniso > 0.80:
            failures.append(
                f"向量空间各向异性过强（无关文本相似度 {aniso:.4f} > 0.80）。"
                "若是通过 PowerShell 等工具测试，先确认请求体按 UTF-8 字节发送、中文没有被破坏"
            )
        if near <= aniso:
            failures.append(f"近义相似度 {near:.4f} 不高于无关相似度 {aniso:.4f}，语义未区分")

        # ⑤ 结论
        print("-" * 64)
        if failures:
            print("[FAIL] 该模型不能用于本项目检索：")
            for item in failures:
                print(f"  · {item}")
            return 1
        print(f"[PASS] 通过。请把维度写入配置：Y2W_EMBEDDING_MODEL={args.model}  Y2W_EMBEDDING_DIMENSIONS={dim}")
        if args.endpoint == "multimodal":
            print(
                "  注意：当前用的是多模态（vision）模型。它能编码纯文本，但文本检索更推荐\n"
                "        开通专用的文本向量模型（更便宜、针对性训练），可用 --list-models 查目录。"
            )
        return 0
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:300]
        print(f"[FAIL] HTTP {exc.response.status_code}: {detail}")
        if "InvalidEndpointOrModel.NotFound" in detail:
            print("  → 模型未开通或 id 不对。先跑 --list-models 看目录，再去控制台「开通管理」开通。")
        return 1
    except Exception as exc:  # noqa: BLE001 - 脚本要给出可读原因
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
