"""自定义业务异常，消息可安全展示给用户"""

import re

# ANSI 颜色码（yt-dlp / ffmpeg 会往 stderr 里塞）
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# 绝对路径（Windows 与类 Unix），避免把服务器目录暴露给用户
_PATH_PATTERNS = (
    re.compile(r"[A-Za-z]:\\[^\s'\"]+"),
    re.compile(r"/(?:home|root|var|opt|srv|tmp|usr)/[^\s'\"]+"),
)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def _mask_paths(text: str) -> str:
    for pattern in _PATH_PATTERNS:
        text = pattern.sub("<path>", text)
    return text


def safe_error_hint(exc: BaseException, prefix: str = "处理异常", limit: int = 120) -> str:
    """把异常压成一句可以安全展示给用户的短提示。

    为什么要这个：任务失败时 `error_message` 过去统一写"处理异常，请稍后重试"，
    真实异常类型被完全吞掉——用户在界面看不到，agent 诊断时也只能看到同一句废话，
    只能去翻日志。这里保留**类名**和**一小段消息**，堆栈仍然只进日志。

    安全边界（对应需求红线 1）：
    - 只取异常消息的**第一行**并截断：SQL 之类的细节通常在后几行，不会被带出来
    - 绝对路径一律替换成 `<path>`
    - 剥掉 ANSI 颜色码
    - 不包含堆栈、不含完整 SQL

    返回形如：``处理异常（TimeoutError: read operation timed out），请稍后重试``
    """
    name = type(exc).__name__
    raw = _strip_ansi(str(exc) or "").strip()
    detail = _mask_paths(raw.splitlines()[0].strip()) if raw else ""
    if len(detail) > limit:
        detail = detail[:limit].rstrip() + "…"
    if detail:
        return f"{prefix}（{name}: {detail}），请稍后重试"
    return f"{prefix}（{name}），请稍后重试"


class BusinessException(Exception):
    """业务异常 —— 消息会正常返回给前端展示"""

    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)
