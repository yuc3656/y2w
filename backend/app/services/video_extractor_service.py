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
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# 支持的 URL 域名模式
SUPPORTED_DOMAINS = [
    r"bilibili\.com",
    r"b23\.tv",
    r"bilibili\.cn",
]

# Bilibili URL 匹配模式
BILIBILI_PATTERNS = [
    re.compile(r"https?://(www\.)?bilibili\.com/video/(BV[\w]+)"),
    re.compile(r"https?://(www\.)?bilibili\.com/video/(av\d+)"),
    re.compile(r"https?://b23\.tv/([\w]+)"),
]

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


def extract_video_id(url: str) -> Optional[str]:
    """从 URL 中提取视频标识（用于文件命名）"""
    for pattern in BILIBILI_PATTERNS:
        match = pattern.search(url)
        if match:
            return match.group(2) if match.lastindex >= 2 else match.group(1)
    parts = url.rstrip("/").split("/")
    return parts[-1] if parts else "video"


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
        # 告知 yt-dlp ffmpeg 所在目录（用于合并音视频流和音频提取后处理）
        "ffmpeg_location": str(Path(settings.ffmpeg.path).parent),
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    }

    if prefer_audio:
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
                "preferredquality": "0",
            }],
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


def _find_downloaded_file(output_path: str, prefer_audio: bool) -> str:
    """查找 yt-dlp 下载后的实际文件路径"""
    if prefer_audio:
        audio_path = Path(output_path).with_suffix(".wav")
        if audio_path.exists():
            return str(audio_path)

    for ext in [".mp4", ".mkv", ".webm", ".mp3", ".wav", ".flac", ".m4a"]:
        candidate = Path(output_path).with_suffix(ext)
        if candidate.exists():
            return str(candidate)

    parent = Path(output_path).parent
    stem = Path(output_path).stem
    candidates = list(parent.glob(f"{stem}*"))
    if candidates:
        return str(candidates[0])

    raise RuntimeError(f"yt-dlp completed but output file not found near: {output_path}")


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
        raise RuntimeError("yt-dlp 未安装，请运行: pip install yt-dlp")

    ydl_opts = _build_ydl_opts(output_path, prefer_audio)
    logger.info(f"yt-dlp extracting: url={url}, output={output_path}, prefer_audio={prefer_audio}")

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.extract_info(url, download=True)

        result_path = _find_downloaded_file(output_path, prefer_audio)
        logger.info(f"yt-dlp extraction completed: {result_path}")
        return result_path
    except Exception as e:
        logger.error(f"yt-dlp extraction failed: {e}")
        # 如果是 412 错误，给出更友好的提示
        err_msg = str(e)
        if "412" in err_msg:
            raise RuntimeError(
                "视频提取失败: Bilibili 反爬拦截（HTTP 412）。"
                "请尝试以下方法之一：\n"
                "1. 关闭 Chrome 浏览器后重试（系统会自动读取 Chrome cookies）\n"
                "2. 在 Chrome 中安装 'Get cookies.txt LOCALLY' 扩展，"
                "导出 bilibili.com 的 cookies.txt 文件，"
                "然后在 config.yaml 中配置 cookie_file 路径"
            ) from e
        raise RuntimeError(f"视频提取失败: {e}") from e


async def extract_video_from_url(
    url: str,
    output_dir: str,
    video_id: Optional[str] = None,
    prefer_audio: bool = True,
) -> str:
    """
    从视频网站 URL 提取音视频并保存到本地

    Args:
        url: 视频网页 URL
        output_dir: 输出目录
        video_id: 视频标识（用于文件命名，可选）
        prefer_audio: 是否优先提取纯音频（默认 True，因为后续需要 ASR 转写）

    Returns:
        下载完成的文件路径
    """
    if not video_id:
        video_id = extract_video_id(url) or "video"

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    output_template = str(Path(output_dir) / video_id)

    return await asyncio.to_thread(
        _run_extract_video, url, output_template, prefer_audio
    )


def get_video_title(url: str) -> Optional[str]:
    """获取视频标题（不下载，仅查询信息）"""
    try:
        import yt_dlp
    except ImportError:
        return None

    ydl_opts = _build_ydl_opts("%(title)s", prefer_audio=False)
    ydl_opts["skip_download"] = True
    ydl_opts["quiet"] = True
    ydl_opts["no_warnings"] = True

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return info.get("title")
    except Exception as e:
        logger.warning(f"Failed to get video title: {e}")
        return None
