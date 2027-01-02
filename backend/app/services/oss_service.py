"""阿里云 OSS 对象存储服务 —— 预签名直传 + 文件下载"""

import json
import logging
from http.client import HTTPConnection, HTTPException
from datetime import date
from pathlib import Path

import oss2

from app.config import settings, _get_server_port
from app.exceptions import BusinessException

logger = logging.getLogger(__name__)
_BINARY = {"Content-Type": "application/octet-stream"}


def budget_allows(size: int = 0) -> bool:
    """CreateHubs owns the shared ledger. Never contact production from dev or tests."""
    port = {3000: 5000, 8001: 5001}.get(_get_server_port())
    if not port:
        return False
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        payload = {"size": size, "accelerated": "oss-accelerate" in settings.oss.endpoint}
        conn.request("POST", "/internal/cloud-budget", json.dumps(payload), {
            "Content-Type": "application/json", "X-CreateHubs": "1",
            "Origin": f"http://127.0.0.1:{port}",
        })
        response = conn.getresponse()
        if response.status != 200:
            return False
        result = json.loads(response.read(1024))
        return isinstance(result, dict) and result.get("allowed") is True
    except (HTTPException, OSError, ValueError):
        return False
    finally:
        conn.close()


def begin_parts(key: str) -> str:
    return _get_bucket().init_multipart_upload(key, headers=_BINARY.copy()).upload_id


def sign_parts(key: str, upload_id: str, first: int, last: int) -> list[str]:
    bucket = _get_bucket()
    return [
        _ensure_https(bucket.sign_url(
            "PUT", key, 1800, headers=_BINARY.copy(),
            params={"partNumber": str(number), "uploadId": upload_id},
        ))
        for number in range(first, last + 1)
    ]


def abort_parts(key: str, upload_id: str | None) -> None:
    if not upload_id:
        return
    try:
        _get_bucket().abort_multipart_upload(key, upload_id)
    except oss2.exceptions.NoSuchUpload:
        pass
    except oss2.exceptions.OssError as exc:
        logger.warning("清理 OSS 分片失败 (%s)", type(exc).__name__)


def inspect_parts(key: str, upload_id: str, part_size: int, size: int, *, complete=False):
    """Use the service's part list, never trust client ETags or require CORS exposure."""
    bucket = _get_bucket()
    count = (size + part_size - 1) // part_size
    try:
        parts = sorted(oss2.PartIterator(bucket, key, upload_id), key=lambda p: p.part_number)
        for part in parts:
            number = part.part_number
            if not 1 <= number <= count or part.size != min(part_size, size - (number - 1) * part_size):
                raise ValueError("分片大小或编号异常，请取消后重新上传")
        if not complete:
            return {p.part_number: p.etag.strip('"').lower() for p in parts}
        if [p.part_number for p in parts] != list(range(1, count + 1)):
            raise ValueError("分片尚未全部上传，请继续上传")
        bucket.complete_multipart_upload(key, upload_id, parts)
    except oss2.exceptions.NoSuchUpload:
        # Complete may have succeeded but its response was lost.
        pass
    if int(bucket.head_object(key).content_length) != size:
        raise ValueError("OSS 文件大小不一致，未开始转写")
    return None


def _get_bucket() -> oss2.Bucket:
    """获取已认证的 OSS Bucket 对象"""
    auth = oss2.Auth(settings.oss.access_key_id, settings.oss.access_key_secret)
    return oss2.Bucket(auth, settings.oss.endpoint, settings.oss.bucket_name)


def _ensure_https(url: str) -> str:
    """oss2 SDK 默认生成 http URL，替换为 https（站点 HTTPS 必须）"""
    return url.replace("http://", "https://", 1)


def generate_object_key(task_id: str, filename: str) -> str:
    """生成 OSS 对象存储路径: uploads/YYYY/MM/DD/{task_id}_{filename}"""
    today = date.today()
    safe_name = Path(filename).name  # 去除路径部分，防目录穿越
    return f"uploads/{today.year}/{today.month:02d}/{today.day:02d}/{task_id}_{safe_name}"


def generate_signed_put_url(object_key: str, expires: int = 3600) -> str:
    """生成预签名 PUT URL，前端可用此 URL 直传文件到 OSS"""
    bucket = _get_bucket()
    # Content-Type 必须与前端 XHR 设置一致，否则签名不匹配
    url = bucket.sign_url("PUT", object_key, expires,
                          headers={"Content-Type": "application/octet-stream"})
    return _ensure_https(url)


def download_to_local(object_key: str, local_path: str | Path) -> None:
    """从 OSS 下载文件到本地路径（流式写入，支持大文件）"""
    if not budget_allows():
        raise BusinessException("云预算已用尽或账单不可用，请重新选择原文件走本地上传")
    local_path = Path(local_path)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    bucket = _get_bucket()
    bucket.get_object_to_file(object_key, str(local_path))


def delete_object(object_key: str) -> None:
    """删除 OSS 中的文件"""
    bucket = _get_bucket()
    bucket.delete_object(object_key)


def file_exists(object_key: str) -> bool:
    """检查 OSS 对象是否存在"""
    bucket = _get_bucket()
    return bucket.object_exists(object_key)


def get_object_size(object_key: str) -> int:
    """获取 OSS 已完成对象的字节数；对象不存在时由 SDK 抛出异常。"""
    bucket = _get_bucket()
    return int(bucket.head_object(object_key).content_length)
