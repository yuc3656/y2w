"""任务诊断服务：agent `diagnose_task` 工具的唯一入口。

安全设计（对应设计文档 3.4，红线 1/3 的落地核心）：

1. **函数签名只有 task_id，没有任何路径参数**。模型无法指定"读哪个文件"，
   path traversal 在这一层就不存在。
2. 日志文件由服务端从 `settings.logging.log_dir` 按 `年/月/日` 目录**枚举**
   得到，再逐个校验 `resolve()` 之后仍在该目录下（双保险）。
3. **逐行只保留包含该 task_id 的行**。日志里其他用户的内容因此不可能出现。
4. 输出按 `max_log_lines` / `max_log_bytes` 截断，防 token 爆炸。
5. 可见性双档：admin/top 默认原文返回（个人练习项目便于调试），普通用户
   白名单字段 + 脱敏。
"""

import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.models.task import TaskStatus, TranscribeTask
from app.models.user import SysUser, UserType

logger = logging.getLogger(__name__)


# ── 不需要当成系统故障的错误关键词（用户原因） ──
# failure_alert_task 也 import 这份清单，避免两份漂移
EXCLUDE_KEYWORDS = [
    "每天仅可转写",      # 每日次数限制
    "单次最大可处理",    # 单次时长限制
    "本月免费时长",      # 月度配额
    "超限，游客每月",    # 游客月度配额
    "超限，本月剩余",    # 普通用户月度配额
    "操作过于频繁",      # 速率限制
    "已取消",            # 用户取消
    "用户取消",          # 取消上传、排队、转写
]

# 异常类名 -> 处理建议。比关键词匹配更可靠：error_message 里已经带了类名。
_TYPE_HINTS = {
    "TimeoutError": "外部服务超时（下载或识别接口），重试通常有效。",
    "ConnectTimeout": "连接外部服务超时，多为网络波动，重试通常有效。",
    "ConnectionError": "网络连接异常，检查网络后重试。",
    "OperationalError": "数据库或外部依赖连接异常，重试通常有效；持续失败请反馈。",
    "InterfaceError": "内部依赖连接被中断，重试通常有效。",
    "InternalError": "内部依赖返回了异常结果，重试后仍失败请反馈。",
    "FileNotFoundError": "找不到输入文件，可能是上传未完成或文件已被清理。",
    "PermissionError": "文件或目录没有访问权限，通常是部署环境问题，请反馈。",
    "ValueError": "数据格式不符合预期，通常与输入文件或链接有关。",
    "RuntimeError": "程序内部状态异常，重试后仍失败请反馈。",
    "JSONDecodeError": "外部接口返回了无法解析的内容，稍后重试或反馈。",
}

STATUS_LABEL = {
    TaskStatus.UPLOADING: "上传中",
    TaskStatus.PENDING: "等待处理",
    TaskStatus.QUEUED: "排队等待",
    TaskStatus.PROCESSING: "转写中",
    TaskStatus.COMPLETED: "已完成",
    TaskStatus.FAILED: "失败",
}

# 普通用户可见的字段由 _task_fields() 的 non-staff 分支实现（白名单式）

# yt-dlp/ffmpeg 会输出 ANSI 颜色码（\x1b[0;31mERROR:...），
# 直接进模型上下文既浪费 token 又干扰理解，统一剥掉
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


_REDACT_PATTERNS = [
    (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer ***"),
    (re.compile(r"(api[_-]?key|access[_-]?token|token|secret|password)\s*[=:]\s*\S+",
                re.IGNORECASE), r"\1=***"),
    (re.compile(r"[A-Za-z0-9+/]{32,}={0,2}"), "***"),          # 长 base64/密钥串
    (re.compile(r"[A-Za-z]:\\[^\s'\"]+"), "<path>"),           # Windows 绝对路径
    (re.compile(r"/(?:home|root|var|opt|srv|tmp)/[^\s'\"]+"), "<path>"),
    (re.compile(r"\b1[3-9]\d{9}\b"), "<phone>"),               # 手机号
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<email>"),
    (re.compile(r"user_no=\d+"), "user_no=*"),
]


def redact(text: str) -> str:
    """把可能带隐私/凭证的片段替换掉；普通用户档位使用。"""
    if not text:
        return ""
    for pattern, repl in _REDACT_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def _is_staff(viewer: Optional[SysUser]) -> bool:
    return bool(viewer and viewer.user_type in (UserType.ADMIN, UserType.TOP))


def _log_root() -> Optional[Path]:
    try:
        return Path(settings.logging.log_dir).resolve()
    except Exception:  # noqa: BLE001
        return None


def _candidate_log_files(days: int = 2) -> list[Path]:
    """按日期目录枚举最近若干天的日志文件，路径完全由服务端决定。"""
    root = _log_root()
    if root is None:
        return []
    files: list[Path] = []
    today = date.today()
    for offset in range(days):
        day = today - timedelta(days=offset)
        directory = root / str(day.year) / f"{day.month:02d}" / f"{day.day:02d}"
        if not directory.is_dir():
            continue
        try:
            for candidate in sorted(directory.glob("app_*.log*")):
                resolved = candidate.resolve()
                # 双保险：解析后仍必须在日志根目录内
                if resolved.is_file() and root in resolved.parents:
                    files.append(resolved)
        except OSError as exc:
            logger.warning("枚举日志目录失败 %s: %s", directory, exc)
    return files


def collect_task_logs(task_id: str) -> tuple[list[str], int]:
    """只取与这个 task_id 相关的日志行；返回 (行列表, 扫描到的总行数)。"""
    if not task_id or len(task_id) < 8:
        return [], 0
    max_lines = settings.diagnosis.max_log_lines
    max_bytes = settings.diagnosis.max_log_bytes
    matched: list[str] = []
    scanned = 0
    for path in _candidate_log_files():
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    scanned += 1
                    if task_id in line:
                        matched.append(strip_ansi(line.rstrip("\n")))
        except OSError as exc:
            logger.warning("读取日志失败 %s: %s", path, exc)
    # 取尾部：越靠后越接近故障点
    if len(matched) > max_lines:
        matched = matched[-max_lines:]
    total_bytes = 0
    trimmed: list[str] = []
    for line in reversed(matched):
        total_bytes += len(line.encode("utf-8"))
        if total_bytes > max_bytes:
            break
        trimmed.append(line)
    return list(reversed(trimmed)), scanned


def classify_failure(task: TranscribeTask) -> tuple[str, str]:
    """把失败原因归类成「用户原因 / 系统原因 / 未知」，并给出处理建议。"""
    message = task.error_message or ""
    if any(keyword in message for keyword in EXCLUDE_KEYWORDS):
        return "user_action", "这是使用限制或用户取消导致的，不是系统故障；按提示调整即可。"
    if task.status != TaskStatus.FAILED:
        return "not_failed", ""
    if not message:
        return "unknown", "任务失败但没有记录具体原因，日志里也找不到关键信息，建议重试一次。"

    # 先按异常类名判断（error_message 现在带类名），比关键词更准
    error_type = extract_error_type(message)
    if error_type in _TYPE_HINTS:
        return "system", _TYPE_HINTS[error_type]
    system_hints = {
        "下载": "视频/音频下载失败，可能是链接失效、需要登录或触发了网站反爬。",
        "412": "视频网站拒绝了请求（反爬），可稍后重试或换一个链接。",
        "unsafe file extension": "链接被识别成网页而不是媒体文件，通常是链接形式不规范。",
        "asr": "语音识别接口报错，重试通常有效；持续失败请反馈。",
        "超时": "外部服务响应超时，重试通常有效。",
        "ffmpeg": "音频提取失败，可能是文件损坏或格式异常。",
    }
    for keyword, hint in system_hints.items():
        if keyword.lower() in message.lower():
            return "system", hint
    return "unknown", "原因不明确，建议重试；若持续失败请把任务编号反馈给我们。"


# 从 "…（ValueError: xxx），请稍后重试" 里抽出异常类名
_ERROR_TYPE_RE = re.compile(r"（([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Timeout))\b")


def extract_error_type(error_message: str) -> str:
    match = _ERROR_TYPE_RE.search(error_message or "")
    return match.group(1) if match else ""


def _task_fields(task: TranscribeTask, staff: bool) -> dict:
    source_host = ""
    if task.source_url:
        try:
            from urllib.parse import urlparse
            source_host = urlparse(task.source_url).hostname or ""
        except Exception:  # noqa: BLE001
            source_host = ""

    common = {
        "task_id": task.task_id,
        "status": task.status.value if task.status else None,
        "status_label": STATUS_LABEL.get(task.status, str(task.status)),
        "task_type": task.task_type.value if task.task_type else None,
        "duration_seconds": round(task.duration or 0, 1),
        "file_size": task.file_size,
        "upload_received_bytes": task.upload_received_bytes,
        "asr_model": task.asr_model,
        "use_oss": bool(task.use_oss),
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "source_host": source_host,
        "title": task.smart_title or task.original_filename,
    }
    if staff:
        common.update({
            "original_filename": task.original_filename,
            "file_path": task.file_path,
            "audio_path": task.audio_path,
            "result_path": task.result_path,
            "oss_key": task.oss_key,
            "source_url": task.source_url,
            "user_no": task.user_no,
            "error_message": strip_ansi(task.error_message or ""),
        })
    else:
        common["error_message"] = redact(strip_ansi(task.error_message or ""))
    return common


def _normalize_task_id(raw: str) -> str:
    """去掉模型可能带上的省略号/引号/空白，只保留编号本体。"""
    value = (raw or "").strip().strip("`'\"")
    # 取第一个非 [A-Za-z0-9_] 字符之前的部分（"y2w_8754c1e9…" -> "y2w_8754c1e9"）
    match = re.match(r"[A-Za-z0-9_]+", value)
    return match.group(0) if match else ""


def _resolve_task(db: Session, viewer: Optional[SysUser], task_id: str, staff: bool):
    """先按完整编号精确查；查不到再按前缀补查（模型有时只拿到截断编号）。

    返回 (task | None, candidates)。多义时 candidates 非空，由调用方提示用户补全。
    """
    exact = db.query(TranscribeTask).filter(TranscribeTask.task_id == task_id).first()
    if exact:
        return exact, []

    # 前缀太短容易撞，至少要 8 位
    if len(task_id) < 8:
        return None, []
    query = db.query(TranscribeTask).filter(TranscribeTask.task_id.like(f"{task_id}%"))
    if not staff:
        if viewer is None:
            return None, []
        query = query.filter(TranscribeTask.user_no == viewer.user_no)
    candidates = query.limit(5).all()
    if len(candidates) == 1:
        logger.info("[agent] 编号前缀匹配成功: %s -> %s", task_id, candidates[0].task_id)
        return candidates[0], []
    return None, candidates


def diagnose_task(db: Session, viewer: Optional[SysUser], task_id: str) -> dict:
    """诊断一个任务。返回结构化结果，由 LLM 转述给用户。"""
    task_id = _normalize_task_id(task_id)
    if not task_id:
        return {"ok": False, "reason": "missing_task_id", "message": "需要提供任务编号"}

    staff = _is_staff(viewer)
    task, candidates = _resolve_task(db, viewer, task_id, staff)
    if task is None and candidates:
        ids = "、".join(item.task_id for item in candidates)
        return {
            "ok": False,
            "reason": "ambiguous",
            "message": f"编号 {task_id} 匹配到多个任务：{ids}。请提供更完整的编号",
        }
    if task is None:
        return {"ok": False, "reason": "not_found", "message": "没有找到这个任务编号"}
    if not staff and (viewer is None or task.user_no != viewer.user_no):
        # 对普通用户不区分"不存在"和"无权"，避免探测
        return {"ok": False, "reason": "not_found", "message": "没有找到这个任务编号"}
    task_id = task.task_id

    logger.info(
        "[agent] diagnose_task task_id=%s by user_no=%s staff=%s",
        task_id, getattr(viewer, "user_no", "-"), staff,
    )

    now = datetime.now()
    updated = task.updated_at or task.created_at or now
    idle_seconds = max(0, int((now - updated).total_seconds()))
    stale = idle_seconds >= settings.diagnosis.stale_seconds
    stuck = (
        task.status in (TaskStatus.PENDING, TaskStatus.QUEUED, TaskStatus.PROCESSING)
        and idle_seconds >= settings.diagnosis.stuck_minutes * 60
    )

    lines, scanned = collect_task_logs(task_id)
    should_redact = (not staff) or settings.diagnosis.redact_for_staff
    if should_redact:
        lines = [redact(line) for line in lines]
    else:
        lines = [line[:2000] for line in lines]

    kind, hint = classify_failure(task)
    result = {
        "ok": True,
        "tier": "staff" if staff else "self",
        "fields": _task_fields(task, staff),
        "idle_seconds": idle_seconds,
        "stale": stale,
        "stuck": stuck,
        "failure_kind": kind,
        "error_type": extract_error_type(task.error_message or ""),
        "hint": hint,
        "log_lines": lines,
        "log_scanned": scanned,
        "log_matched": len(lines),
        "log_truncated": len(lines) >= settings.diagnosis.max_log_lines,
    }
    if not lines:
        result["log_note"] = "未找到与该任务编号相关的日志行"
    return result


def format_for_model(report: dict, max_chars: int = 3500) -> str:
    """把诊断结果压成给模型看的紧凑文本（受 max_chars 限制）。"""
    if not report.get("ok"):
        return f"诊断未执行：{report.get('message', report.get('reason'))}"
    fields = report["fields"]
    parts = [
        f"任务 {fields['task_id']}",
        f"状态：{fields['status_label']}（{fields['status']}）",
        f"类型：{fields['task_type']}  ASR：{fields['asr_model']}",
        f"创建：{fields['created_at']}  最近更新：{fields['updated_at']}",
        f"无进展时长：{report['idle_seconds']} 秒"
        f"{'（停滞）' if report['stale'] else ''}"
        f"{'（可能卡住）' if report['stuck'] else ''}",
    ]
    if fields.get("duration_seconds"):
        parts.append(f"音视频时长：{fields['duration_seconds']} 秒")
    if fields.get("source_host"):
        parts.append(f"来源站点：{fields['source_host']}")
    if report.get("error_type"):
        parts.append(f"异常类型：{report['error_type']}")
    if fields.get("error_message"):
        parts.append(f"错误信息：{fields['error_message']}")
    parts.append(f"归类：{report['failure_kind']}。建议：{report['hint']}")
    if report["log_lines"]:
        parts.append(f"相关日志（{report['log_matched']} 行，扫描 {report['log_scanned']} 行）：")
        parts.append("\n".join(report["log_lines"]))
    else:
        parts.append("相关日志：无")
    text = "\n".join(parts)
    return text[:max_chars]
