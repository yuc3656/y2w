"""移动盘只在显式初始化时绑定。所有文件先在目标卷落盘、回读，禁止覆盖已有文件。"""
import hashlib
import os
import re
import shutil
import stat
from pathlib import Path
from tempfile import TemporaryFile
from uuid import uuid4

from app.config import ArchiveConfig


class Offline(Exception):
    """未挂载、换盘或丢失身份标识。"""


class Conflict(Exception):
    """单个任务文件不完整、已变动或目标冲突。"""


def checked(root: Path, relative: str) -> Path:
    # 包括不存在的末级目录。拒绝中间的符号链接和 Windows 目录联接。
    path = root / relative
    if (not path.is_relative_to(root) or ".." in path.parts or path.resolve() != path
            or any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                   for p in (path, *path.parents) if p.is_relative_to(root))):
        raise Conflict(f"不安全的路径: {path}")
    return path


def fingerprint(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_nlink > 1:
        raise Conflict(f"非独占常规文件或空文件: {path}")
    return info.st_size, info.st_mtime_ns, info.st_ino


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archive_relative(rel):
    """旧版冒号文件名在 NTFS 上是备用数据流。exFAT 上将其存为独立文件。"""
    path = Path(rel)
    if os.name == "nt" and ":" in path.name:
        base, stream = path.name.split(":", 1)
        if not base or not stream or ":" in stream or stream.startswith("$"):
            raise Conflict("无法识别的备用数据流")
        name = "stream-" + hashlib.sha256(rel.encode()).hexdigest() + path.suffix
        return path.with_name(name).as_posix()
    return rel


def _publish(temp, final):
    # Windows rename 自带 no-replace 语义，POSIX 使用同卷硬链接避免覆盖。
    if os.name == "nt" and ":" in final.name:
        # Windows 不允许将普通文件 rename 到备用流。只在恢复时写新流。
        with temp.open("rb") as src, final.open("xb") as dst:
            shutil.copyfileobj(src, dst)
            _sync(dst)
        if checksum(final) != checksum(temp):
            raise Conflict("恢复备用数据流校验失败")
        temp.unlink()
    elif os.name == "nt":
        temp.rename(final)
    else:
        os.link(temp, final)
        temp.unlink()


def _sync(stream):
    stream.flush()
    os.fsync(stream.fileno())


def _staging_file(path):
    # 仅重建本任务的临时文件，不能跟随旧文件的硬链接原地截断。
    if path.exists():
        if not path.is_file() or path.stat().st_nlink > 1:
            raise Conflict(f"异常的临时文件: {path}")
        path.unlink()
    return path.open("xb")


class ArchiveDisk:
    def __init__(self, cfg: ArchiveConfig, source: Path):
        self.source = source
        self.root = Path(cfg.root)
        if (not self.root.is_absolute() or self.root == self.root.parent
                or self.root.is_relative_to(source) or source.is_relative_to(self.root)
                or ".." in self.root.parts):
            raise ValueError("请配置独立的归档根目录")
        self.cfg = cfg

    def initialize(self):
        if self.cfg.disk_id or self.root.resolve() != self.root:
            raise ValueError("请使用未绑定的空目录")
        self.root.mkdir(exist_ok=True)  # 要求上层目录已经存在
        if any(self.root.iterdir()):
            raise ValueError("归档目录非空，不覆盖")
        disk_id = uuid4().hex
        with (self.root / ".archive-id").open("x", encoding="ascii") as stream:
            stream.write(disk_id)
            _sync(stream)
        return disk_id

    def check(self):
        try:
            if (re.fullmatch("[a-f0-9]{32}", self.cfg.disk_id)
                    and checked(self.root, ".archive-id").read_bytes() == self.cfg.disk_id.encode("ascii")):
                return
        except (OSError, Conflict):
            pass
        raise Offline("移动硬盘未连接或身份不符")

    def require_space(self, size):
        self.check()
        if shutil.disk_usage(self.root).free < size + self.cfg.reserve_mb * 1024**2:
            raise OSError("归档盘空间不足")

    def probe(self):
        self.require_space(0)
        with TemporaryFile(dir=self.root) as stream:
            stream.write(b"y2w")
            _sync(stream)

    def manifest(self, task_id, content):
        self.check()
        path = checked(self.root, f"manifests/{task_id}.json")
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            temp = checked(self.root, f".staging/{task_id}.json.part")
            temp.parent.mkdir(exist_ok=True)
            with _staging_file(temp) as stream:
                stream.write(content)
                _sync(stream)
            self.check()
            _publish(temp, path)
        if path.read_bytes() != content:
            raise Conflict(f"归档清单冲突: {task_id}")

    def transfer(self, source, target, expected=None):
        """双向共用，恢复时必须提供本地登记的摘要。"""
        self.check()
        size = fingerprint(source)[0]
        if target.exists():
            digest = checksum(source)
            if (expected and digest != expected) or fingerprint(target)[0] != size or checksum(target) != digest:
                raise Conflict(f"已存在的文件校验不符: {target}")
            return digest
        target.parent.mkdir(parents=True, exist_ok=True)
        if expected:
            temp = checked(target.parent, f".restore-{expected}.part")
        else:
            logical = self.root / source.relative_to(self.source)
            key = hashlib.sha256(str(logical).encode()).hexdigest()
            temp = checked(self.root, f".staging/{key}.part")
            temp.parent.mkdir(exist_ok=True)
        h = hashlib.sha256()
        with source.open("rb") as src, _staging_file(temp) as dst:
            while block := src.read(1024 * 1024):
                h.update(block)
                dst.write(block)
            _sync(dst)
        digest = h.hexdigest()
        if (expected and digest != expected) or fingerprint(temp)[0] != size or checksum(temp) != digest:
            raise Conflict(f"复制校验失败: {target}")
        self.check()
        _publish(temp, target)
        return digest
