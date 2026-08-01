"""阿里云 OSS 对象存储服务 —— 预签名直传 + 文件下载"""

from datetime import date
from pathlib import Path

import oss2

from app.config import settings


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
