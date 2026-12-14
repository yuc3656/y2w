"""视频提取服务 - 使用 yt-dlp 从视频网站提取音视频

支持 Bilibili 等视频网站，通过 yt-dlp 提取视频/音频并保存到本地。
Cookie 策略：
  1. 配置的 cookiefile（推荐，需用户通过浏览器扩展导出 Netscape 格式 cookies.txt）
  2. 手动提取 Chrome cookies（Chrome 未运行时可自动提取）
  3. 无 cookie 兜底（部分视频可能因 412 失败）

使用 asyncio.to_thread 在线程池中执行同步 yt-dlp 调用，
避免 Windows 上 asyncio subprocess 的 NotImplementedError 问题。
"""

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from app.config import settings
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)

# 支持的 URL 域名模式
SUPPORTED_DOMAINS = [
    r"bilibili\.com",
    r"b23\.tv",
    r"bilibili\.cn",
    r"bili2233\.cn",
]

# 短视频分享域名：路径里只有短码，必须先跟随重定向才能拿到真实播放页
SHORT_LINK_DOMAINS = [
    r"b23\.tv",
    r"bili2233\.cn",
    r"bilibili\.cn",
]

# 短链域名别名：bilibili.cn 的证书只签给 bili2233.cn（实测
# "SSL: CERTIFICATE_VERIFY_FAILED Hostname mismatch"），同名短链改走别名解析
_SHORT_LINK_ALIASES = {
    "bilibili.cn": "bili2233.cn",
    "www.bilibili.cn": "bili2233.cn",
}

# 视频标识：BV 号（BV + 10 位）或 av 号。B 站播放页经常带语言/场景前缀
# （/pt/video/BVxxx、/zh-Hans/video/BVxxx），也可能直接是 /BVxxx 或 player.html?bvid=BVxxx，
# 所以不在 URL 里按固定位置匹配，而是"在整个路径/参数里找标识"。
_VIDEO_ID_RE = re.compile(r"[Bb][Vv][0-9A-Za-z]{10}|[Aa][Vv]\d+")

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
)

# yt-dlp 的报错里带终端着色转义（日志里出现过 "\x1b[0;31mERROR:\x1b[0m"），
# 落库被前端展示前必须清掉，否则用户看到的是一堆乱码标记。
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# Chrome cookie 缓存
_cookie_cache_path: Optional[str] = None
_cookie_cache_time: float = 0
_COOKIE_CACHE_TTL = 1800  # 30 分钟


def is_supported_url(url: str) -> bool:
    """判断 URL 是否为支持的视频网站"""
    for pattern in SUPPORTED_DOMAINS:
        if re.search(pattern, url):
            return True
    return False


def _find_video_id(text: Optional[str]) -> Optional[str]:
    """在任意字符串（URL 路径、bvid 查询参数）中找出 BV 号 / av 号"""
    match = _VIDEO_ID_RE.search(text or "")
    if not match:
        return None
    vid = match.group(0)
    # BV 前缀固定大写；后半段大小写敏感，必须原样保留，否则会取到不存在的视频
    return "BV" + vid[2:] if vid[:2].lower() == "bv" else "av" + vid[2:]


def extract_video_id(url: str) -> Optional[str]:
    """从 URL 中提取视频标识（用于文件命名）

    直接取路径最后一段会抓到 ?vd_source=... 这类查询串（历史 bug：
    输出文件被命名成 "?vd_source=41de6edc..."），所以先找 BV/av 号。
    """
    try:
        parsed = urlsplit(url or "")
        path = parsed.path or ""
    except ValueError:
        path, parsed = (url or ""), None

    vid = _find_video_id(path)
    if not vid and parsed is not None:
        vid = _find_video_id((parse_qs(parsed.query).get("bvid") or [""])[0])
    if vid:
        return vid

    # 短链（b23.tv/LaF7eja）：路径本身就是标识
    segments = [p for p in path.split("/") if p]
    return segments[-1] if segments else "video"

def _resolve_short_link(url: str, timeout: float = 10.0) -> Optional[str]:
    """跟随短链重定向，返回最终地址；失败返回 None（调用方回退到原 URL）"""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None

    candidates = [url]
    alias = _SHORT_LINK_ALIASES.get((parsed.netloc or "").lower())
    if alias:
        candidates.append(urlunsplit((parsed.scheme, alias, parsed.path, parsed.query, "")))

    for candidate in candidates:
        try:
            request = Request(candidate, headers={"User-Agent": _USER_AGENT})
            with urlopen(request, timeout=timeout) as response:
                final = response.geturl()
            if final:
                return final
        except Exception as e:
            logger.warning(f"Failed to resolve short link {candidate}: {e}")
    return None


def normalize_bilibili_url(url: str, _depth: int = 0) -> str:
    """把 B 站的非规范播放页链接归一化成 https://www.bilibili.com/video/{id}/

    这些写法在浏览器里都能正常播放，但 yt-dlp 的 BiliBili 提取器只认
    /video/{id} 路径，认不出就退化成 generic 提取器：它只能读到页面里的
    og:video（player.bilibili.com/player.html，og:video:type=text/html），
    yt-dlp 出于安全考虑拒绝 html 扩展名，任务直接失败：
        The extracted extension ('html') is unusual and will be skipped
    出问题的真实形态：/pt/video/BVxxx、/zh-Hans/video/BVxxx、/BVxxx、
    b23.tv 短链（重定向后同样落在 /zh-Hans/video/BVxxx）等。

    查询串（?p=2 分 P、?t=时间点、分享追踪参数）原样保留。
    """
    if not url or not is_supported_url(url):
        return url

    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return url

    vid = _find_video_id(parsed.path)
    if not vid:
        # 播放器页把标识放在查询参数里：player.html?bvid=BVxxx
        vid = _find_video_id((parse_qs(parsed.query).get("bvid") or [""])[0])
    if not vid and _depth < 2 and any(re.search(p, parsed.netloc or "") for p in SHORT_LINK_DOMAINS):
        # 短链路径里只有短码：先跟随重定向拿到真实播放页再归一化
        resolved = _resolve_short_link(url)
        if resolved and resolved != url:
            return normalize_bilibili_url(resolved, _depth + 1)
    if not vid:
        return url

    return urlunsplit(
        ("https", "www.bilibili.com", f"/video/{vid}/", parsed.query, "")
    )


# ==================== Chrome Cookie 提取 ====================

def _dpapi_decrypt(encrypted: bytes) -> bytes:
    """使用 Windows DPAPI 解密数据（通过 ctypes，无需 pywin32）"""
    import ctypes
    import ctypes.wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", ctypes.wintypes.DWORD),
                     ("pbData", ctypes.POINTER(ctypes.c_char))]

    blob_in = DATA_BLOB()
    blob_in.cbData = len(encrypted)
    blob_in.pbData = ctypes.create_string_buffer(encrypted, len(encrypted))

    blob_out = DATA_BLOB()

    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise RuntimeError("DPAPI CryptUnprotectData failed")

    result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return result


def _get_chrome_encryption_key() -> Optional[bytes]:
    """读取 Chrome Local State 中的加密密钥并用 DPAPI 解密"""
    user_data_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
    local_state_path = user_data_dir / "Local State"
    if not local_state_path.exists():
        return None

    try:
        local_state = json.loads(local_state_path.read_text(encoding="utf-8"))
        encrypted_key = base64.b64decode(local_state["os_crypt"]["encrypted_key"])
        encrypted_key = encrypted_key[5:]  # 去掉 'DPAPI' 前缀
        return _dpapi_decrypt(encrypted_key)
    except Exception as e:
        logger.warning(f"Failed to decrypt Chrome encryption key: {e}")
        return None


def _decrypt_cookie_value(encrypted_value: bytes, key: bytes) -> Optional[str]:
    """解密 Chrome cookie 值（支持 v10/v20 AES-GCM 和旧版 DPAPI）"""
    if not encrypted_value:
        return ""

    # Chrome v10/v20: AES-256-GCM
    if encrypted_value[:3] in (b"v10", b"v20"):
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            nonce = encrypted_value[3:3 + 12]
            ciphertext_and_tag = encrypted_value[3 + 12:]
            aesgcm = AESGCM(key)
            decrypted = aesgcm.decrypt(nonce, ciphertext_and_tag, None)
            return decrypted.decode("utf-8")
        except Exception as e:
            logger.debug(f"AES-GCM cookie decryption failed: {e}")
            return None

    # 旧版 DPAPI
    try:
        return _dpapi_decrypt(encrypted_value).decode("utf-8")
    except Exception:
        return None


def _copy_locked_file(src: Path, dst: Path) -> bool:
    """
    复制被 Chrome 锁定的文件

    尝试多种方式：
    1. shutil.copy2（Chrome 未运行时可用）
    2. 二进制 read_bytes（部分 Windows 版本可用）
    3. Windows API 的 CopyFile with FILE_SHARE_READ
    """
    # 方法1: 标准复制
    try:
        shutil.copy2(str(src), str(dst))
        return True
    except (PermissionError, OSError):
        pass

    # 方法2: 二进制读写
    try:
        dst.write_bytes(src.read_bytes())
        return True
    except (PermissionError, OSError):
        pass

    # 方法3: Windows API 带共享读标志
    try:
        import ctypes
        import ctypes.wintypes

        kernel32 = ctypes.windll.kernel32

        GENERIC_READ = 0x80000000
        FILE_SHARE_READ = 0x00000001
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = ctypes.wintypes.HANDLE(-1).value

        # 打开源文件（允许共享读取）
        src_w = ctypes.create_unicode_buffer(str(src))
        h_src = kernel32.CreateFileW(
            src_w, GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None
        )
        if h_src == INVALID_HANDLE_VALUE:
            return False

        # 创建目标文件
        dst_w = ctypes.create_unicode_buffer(str(dst))
        GENERIC_WRITE = 0x40000000
        CREATE_ALWAYS = 2
        h_dst = kernel32.CreateFileW(
            dst_w, GENERIC_WRITE, 0, None, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, None
        )
        if h_dst == INVALID_HANDLE_VALUE:
            kernel32.CloseHandle(h_src)
            return False

        # 读取并写入
        buf_size = 65536
        buf = ctypes.create_string_buffer(buf_size)
        read = ctypes.wintypes.DWORD()
        written = ctypes.wintypes.DWORD()

        while True:
            if not kernel32.ReadFile(h_src, buf, buf_size, ctypes.byref(read), None):
                break
            if read.value == 0:
                break
            kernel32.WriteFile(h_dst, buf, read, ctypes.byref(written), None)

        kernel32.CloseHandle(h_src)
        kernel32.CloseHandle(h_dst)
        return dst.exists() and dst.stat().st_size > 0

    except Exception as e:
        logger.debug(f"Windows API copy also failed: {e}")
        return False


def _extract_chrome_cookies(domain: str = ".bilibili.com") -> Optional[str]:
    """
    从 Chrome 提取指定域名的 cookies 并生成 Netscape 格式的 cookies.txt

    即使 Chrome 正在运行也尽量工作（使用 Windows API 共享读取）。

    Returns:
        cookies.txt 文件路径，失败返回 None
    """
    import time

    global _cookie_cache_path, _cookie_cache_time

    # 检查缓存
    if _cookie_cache_path and Path(_cookie_cache_path).exists():
        if time.time() - _cookie_cache_time < _COOKIE_CACHE_TTL:
            logger.info("Using cached cookies.txt")
            return _cookie_cache_path

    user_data_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
    if not user_data_dir.exists():
        logger.warning("Chrome user data directory not found")
        return None

    # 获取加密密钥
    encryption_key = _get_chrome_encryption_key()
    if not encryption_key:
        logger.warning("Failed to get Chrome encryption key")
        return None

    # 查找所有 Profile 的 Cookies 文件（支持旧版 */Cookies 和新版 */Network/Cookies）
    cookie_files = list(user_data_dir.rglob("Cookies"))
    cookie_files = [p for p in cookie_files if "Extension" not in p.name]
    if not cookie_files:
        logger.warning("No Chrome cookie database found")
        return None

    all_cookies = []

    for cookie_path in cookie_files:
        # 复制到临时文件（绕过 Chrome 的文件锁）
        tmp_dir = tempfile.mkdtemp(prefix="y2w_cookies_")
        tmp_db = Path(tmp_dir) / "Cookies"

        if not _copy_locked_file(cookie_path, tmp_db):
            logger.debug(f"Cannot copy cookie DB (Chrome may be running): {cookie_path}")
            continue

        try:
            conn = sqlite3.connect(str(tmp_db))
            cursor = conn.cursor()
            cursor.execute(
                "SELECT host_key, name, encrypted_value, path, expires_utc, is_secure, is_httponly "
                "FROM cookies WHERE host_key LIKE ?",
                (f"%{domain}%",),
            )

            for host_key, name, encrypted_value, path, expires_utc, is_secure, is_httponly in cursor.fetchall():
                value = _decrypt_cookie_value(encrypted_value, encryption_key)
                if value is not None:
                    if expires_utc and expires_utc > 0:
                        expires = int((expires_utc - 11644473600000000) / 1000000)
                    else:
                        expires = 0

                    secure = "TRUE" if is_secure else "FALSE"
                    prefix = "#HttpOnly_" if is_httponly else ""
                    all_cookies.append(
                        f"{prefix}{host_key}\tTRUE\t{path}\t{secure}\t{expires}\t{name}\t{value}"
                    )

            conn.close()
        except Exception as e:
            logger.debug(f"Failed to read cookies from {cookie_path}: {e}")
        finally:
            try:
                tmp_db.unlink(missing_ok=True)
                Path(tmp_dir).rmdir()
            except Exception:
                pass

    if not all_cookies:
        logger.warning(f"No cookies found for domain {domain}")
        return None

    # 写入 cookies.txt
    cookies_txt_path = Path(tempfile.gettempdir()) / "y2w_bilibili_cookies.txt"
    lines = ["# Netscape HTTP Cookie File", ""] + all_cookies
    cookies_txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    _cookie_cache_path = str(cookies_txt_path)
    _cookie_cache_time = time.time()

    logger.info(f"Chrome cookies extracted: {len(all_cookies)} cookies for {domain} -> {cookies_txt_path}")
    return str(cookies_txt_path)


# ==================== yt-dlp 核心 ====================

def _build_ydl_opts(output_path: str, prefer_audio: bool) -> dict:
    """构建 yt-dlp 选项，包含反反爬策略"""
    ydl_opts = {
        "outtmpl": output_path,
        "writesubtitles": False,
        "writethumbnail": False,
        "quiet": False,
        "no_warnings": True,
        "overwrites": True,
        "clean_infojson": True,
        # 只看一条视频：B 站合集/多P（如 80P 的系列课）在链接不带 ?p= 时会被
        # 当成播放列表，默认会把每个分P 都下下来（几百 MB 且毫无意义，后续
        # ASR 也只用一条音轨）
        "noplaylist": True,
        # 告知 yt-dlp ffmpeg 所在目录（用于合并音视频流和音频提取后处理）
        "ffmpeg_location": str(Path(settings.ffmpeg.path).parent),
        # 网络稳定性：socket 超时和重试
        "socket_timeout": 30,
        "retries": 10,
        "fragment_retries": 10,
        "http_headers": {
            "User-Agent": _USER_AGENT,
            "Referer": "https://www.bilibili.com",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    }

    if prefer_audio:
        ydl_opts.update({
            "format": "bestaudio/best",
        })
    else:
        ydl_opts.update({
            "format": "bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
        })

    # Cookie 策略：配置的 cookiefile > 手动提取 Chrome cookies > 无
    configured = settings.video_extractor.cookie_file
    if configured and Path(configured).exists():
        ydl_opts["cookiefile"] = configured
        logger.info(f"Using configured cookiefile: {configured}")
    else:
        cookie_txt = _extract_chrome_cookies()
        if cookie_txt:
            ydl_opts["cookiefile"] = cookie_txt
            logger.info(f"Using auto-extracted Chrome cookies: {cookie_txt}")
        else:
            logger.warning(
                "No cookies available. Bilibili extraction may fail with HTTP 412. "
                "Solutions: 1) Close Chrome browser and retry; "
                "2) Export cookies.txt from browser extension (e.g. 'Get cookies.txt LOCALLY') "
                "and configure cookie_file in config.yaml"
            )

    return ydl_opts


def _find_downloaded_file(output_path: str, prefer_audio: bool = False) -> str:
    """查找 yt-dlp 下载后的实际文件路径"""
    for ext in [".m4a", ".aac", ".opus", ".mp3", ".flac", ".wav", ".mp4", ".mkv", ".webm"]:
        candidate = Path(output_path).with_suffix(ext)
        if candidate.exists():
            return str(candidate)

    parent = Path(output_path).parent
    stem = Path(output_path).stem
    candidates = list(parent.glob(f"{stem}*"))
    if candidates:
        return str(candidates[0])

    raise RuntimeError(f"yt-dlp completed but output file not found near: {output_path}")


def _clean_ytdlp_error(error: Exception) -> str:
    """去掉终端着色转义和多余空白，得到可落库的报错文本"""
    raw = _ANSI_ESCAPE_RE.sub("", str(error))
    return re.sub(r"\s+", " ", raw).strip()


def _friendly_extract_error(raw: str) -> str:
    """把 yt-dlp 的英文报错翻译成用户能据此行动的提示

    这些消息会通过 BusinessException 写进 task.error_message 直接展示给用户，
    过去所有提取失败都只落"处理异常，请稍后重试"，用户无从判断原因。
    """
    lowered = raw.lower()

    if "412" in raw:
        return (
            "视频提取失败：Bilibili 反爬拦截（HTTP 412）。"
            "请关闭 Chrome 浏览器后重试，或配置有效的 cookies.txt（config.yaml 的 cookie_file）"
        )
    if "unsafe file extension" in lowered or "unusual" in lowered:
        return (
            "视频提取失败：无法识别该 Bilibili 链接。请在浏览器里打开视频，"
            "复制地址栏中形如 https://www.bilibili.com/video/BVxxxxxxxxxx 的链接后重试"
        )
    if "initial state" in lowered:
        return (
            "视频提取失败：B 站返回的播放页缺少必要数据（该视频的页面被降级），"
            "请稍后重试或换一个视频"
        )
    if "unsupported url" in lowered:
        return "视频提取失败：暂不支持该链接，请确认是 Bilibili 视频播放页地址"
    if "timed out" in lowered or "timeout" in lowered:
        return "视频提取失败：下载超时，请稍后重试"
    if any(key in lowered for key in ("private", "premium", "need login", "需要登录", "大会员")):
        return "视频提取失败：该视频需要登录或大会员权限，请配置有效 cookies 后重试"
    if any(key in lowered for key in ("404", "not found", "unavailable", "deleted", "不存在", "已删除", "已下架")):
        return "视频提取失败：视频不存在或已被删除/下架"
    return f"视频提取失败：{raw[:200]}"


def _run_extract_video(url: str, output_path: str, prefer_audio: bool = False) -> str:
    """
    同步执行 yt-dlp 提取视频/音频

    Args:
        url: 视频网页 URL
        output_path: 输出文件路径模板（不含扩展名）
        prefer_audio: 是否优先提取纯音频

    Returns:
        下载完成的文件路径
    """
    try:
        import yt_dlp
    except ImportError:
        raise BusinessException("视频提取组件未安装（yt-dlp），请联系管理员")

    ydl_opts = _build_ydl_opts(output_path, prefer_audio)
    logger.info(f"yt-dlp extracting: url={url}, output={output_path}, prefer_audio={prefer_audio}")

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

        result_path = _find_downloaded_file(output_path, prefer_audio)
        title = info.get("title") if info else None
        logger.info(f"yt-dlp extraction completed: {result_path}, title={title}")
        return result_path, title
    except Exception as e:
        raw = _clean_ytdlp_error(e)
        logger.error(f"yt-dlp extraction failed: {raw}")
        # BusinessException 的消息会落库并展示给用户（task_service 里有专门分支）
        raise BusinessException(_friendly_extract_error(raw)) from e


# ==================== B 站公开 API 兜底 ====================
# 部分视频的播放页会被 B 站降级成"空壳"：HTML 里连 window.__INITIAL_STATE__ 都没有
# （实测 2026-11，/video/BV1uvs16VE2w 各种 UA/cookie/设备形态都只回 ~10KB 空壳，
# 换上最新版 yt-dlp 依然报 "Unable to extract initial state"）。
# 这类视频用公开 API 仍然完整可用：view 给标题与分P，playurl 给音频流，
# 所以我们绕开网页，直接按 API 取音频。

_BILIBILI_API_VIEW = "https://api.bilibili.com/x/web-interface/view"
_BILIBILI_API_PLAYURL = "https://api.bilibili.com/x/player/playurl"

# 媒体流（*.bilivideo.com）同样校验 Referer，缺了会 403
_BILIBILI_API_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Referer": "https://www.bilibili.com",
    "Accept": "application/json, text/plain, */*",
}


def _query_int(query: str, name: str) -> Optional[int]:
    """从查询串里取一个整数参数（?p=2）"""
    values = parse_qs(query or "").get(name)
    if not values:
        return None
    match = re.search(r"\d+", values[-1] or "")
    return int(match.group(0)) if match else None


def _bilibili_api_json(api_url: str, params: dict, timeout: float = 20.0) -> dict:
    """调用 B 站公开接口，返回 data 部分；接口级错误转成 BusinessException"""
    query = urlencode({k: v for k, v in params.items() if v is not None})
    request = Request(f"{api_url}?{query}", headers=_BILIBILI_API_HEADERS)
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as e:
        raise BusinessException(f"视频提取失败：调用 B 站接口失败（{_clean_ytdlp_error(e)}）") from e
    if payload.get("code") != 0:
        raise BusinessException(
            f"视频提取失败：B 站接口返回 {payload.get('code')} - {payload.get('message') or '未知错误'}"
        )
    return payload.get("data") or {}


def _download_stream(stream_url: str, target: Path, timeout: float = 120.0) -> None:
    """按 B 站要求带上 Referer 下载媒体流"""
    request = Request(stream_url, headers=_BILIBILI_API_HEADERS)
    with urlopen(request, timeout=timeout) as response, open(target, "wb") as fh:
        shutil.copyfileobj(response, fh)


def _extract_via_bilibili_api(url: str, output_path: str) -> Tuple[str, Optional[str]]:
    """网页被降级时的兜底：view 取标题/分P，playurl 取音频流后直接下载

    Returns:
        (下载的文件路径, 视频标题)
    """
    parsed = urlsplit(url)
    vid = _find_video_id(parsed.path) or _find_video_id(
        (parse_qs(parsed.query).get("bvid") or [""])[0]
    )
    if not vid:
        raise BusinessException("视频提取失败：无法从链接中识别 B 站视频号")
    id_params = {"bvid": vid} if vid[:2].lower() == "bv" else {"aid": vid[2:]}

    info = _bilibili_api_json(_BILIBILI_API_VIEW, id_params)
    title = info.get("title")
    pages = info.get("pages") or []
    part_no = _query_int(parsed.query, "p")
    cid = None
    if part_no:
        cid = next((page.get("cid") for page in pages if page.get("page") == part_no), None)
    if not cid:
        cid = info.get("cid") or next((page.get("cid") for page in pages if page.get("cid")), None)
    if not cid:
        raise BusinessException("视频提取失败：B 站接口没有返回可用的分P信息")

    play = _bilibili_api_json(
        _BILIBILI_API_PLAYURL,
        {**id_params, "cid": cid, "qn": 0, "fnval": 16, "fourk": 1},
    )

    audios = (play.get("dash") or {}).get("audio") or []
    if audios:
        # 取码率最高的一条音频；backupUrl 是同一文件的备用域名
        best = max(audios, key=lambda item: item.get("bandwidth") or 0)
        candidates = [best.get("baseUrl") or best.get("base_url")]
        candidates += list(best.get("backupUrl") or [])
        ext = ".m4a"
    else:
        durl = (play.get("durl") or [{}])[0]
        candidates = [durl.get("url")]
        candidates += list(durl.get("backup_url") or [])
        ext = ".mp4"
    candidates = [candidate for candidate in candidates if candidate]
    if not candidates:
        raise BusinessException(
            "视频提取失败：B 站没有返回可用的音频流（可能是付费、受限或已下架内容）"
        )

    target = Path(f"{output_path}{ext}")
    target.parent.mkdir(parents=True, exist_ok=True)
    last_error = "未知错误"
    for stream_url in candidates:
        try:
            _download_stream(stream_url, target)
            size = target.stat().st_size if target.exists() else 0
            if size > 0:
                logger.info(
                    f"Bilibili API fallback completed: {target} ({size} bytes), title={title}"
                )
                return str(target), title
            last_error = "下载结果为空"
        except Exception as e:
            last_error = _clean_ytdlp_error(e)
            logger.warning(f"Bilibili API stream download failed: {last_error}")
    raise BusinessException(f"视频提取失败：音频下载失败（{last_error}）")


async def extract_video_from_url(
    url: str,
    output_dir: str,
    video_id: Optional[str] = None,
    prefer_audio: bool = True,
) -> Tuple[str, Optional[str]]:
    """
    从视频网站 URL 提取音视频并保存到本地

    Args:
        url: 视频网页 URL
        output_dir: 输出目录
        video_id: 视频标识（用于文件命名，可选）
        prefer_audio: 是否优先提取纯音频（默认 True，因为后续需要 ASR 转写）

    Returns:
        (下载完成的文件路径, 视频标题或 None)

    Raises:
        BusinessException: 提取失败，消息可直接展示给用户
    """
    # 先归一化链接：/pt/video/BVxxx、/zh-Hans/video/BVxxx、短链等写法
    # yt-dlp 的 BiliBili 提取器认不出，会退化成 generic 提取器并以
    # "unsafe file extension: 'html'" 失败
    target_url = await asyncio.to_thread(normalize_bilibili_url, url)
    if target_url != url:
        logger.info(f"Normalized video URL: {url} -> {target_url}")

    # 文件命名优先用归一化后的 BV/av 号（短链的短码、查询串都不能当文件名）
    video_id = extract_video_id(target_url) or video_id or "video"
    # 文件名兜底：避免把非法字符（? : / 等）写进路径
    video_id = re.sub(r'[<>:"/\\|?*\s]+', "_", str(video_id)).strip("._") or "video"

    await asyncio.to_thread(Path(output_dir).mkdir, parents=True, exist_ok=True)

    output_template = str(Path(output_dir) / video_id)

    try:
        return await asyncio.to_thread(
            _run_extract_video, target_url, output_template, prefer_audio
        )
    except BusinessException as primary_error:
        # 网页解析失败时再用公开 API 兜底：B 站把某些视频的播放页降级成空壳后，
        # yt-dlp 的网页路径必然失败，但 view/playurl 接口仍然可用
        if not _find_video_id(urlsplit(target_url).path or ""):
            raise
        logger.warning(
            f"yt-dlp extraction failed, retrying via Bilibili API: {primary_error.message}"
        )
        try:
            return await asyncio.to_thread(
                _extract_via_bilibili_api, target_url, output_template
            )
        except BusinessException as fallback_error:
            raise BusinessException(
                f"{primary_error.message}（API 兜底也失败：{fallback_error.message}）"
            ) from primary_error
