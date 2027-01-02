"""数据库模型定义"""

import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, DateTime, Enum, Float, Integer, String, Text, func
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TaskType(str, enum.Enum):
    UPLOAD = "upload"
    URL = "url"


class TaskStatus(str, enum.Enum):
    UPLOADING = "uploading"
    PENDING = "pending"
    QUEUED = "queued"        # 排队等待信号量
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class TranscribeTask(Base):
    """转写任务表"""
    __tablename__ = "transcribe_task"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_no: Mapped[int | None] = mapped_column(Integer, comment="客户编号，关联sys_user")
    task_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="任务唯一标识")
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    task_type: Mapped[TaskType] = mapped_column(
        Enum(TaskType), default=TaskType.UPLOAD, comment="任务类型: upload/url"
    )
    source_url: Mapped[str | None] = mapped_column(String(1024), comment="URL来源地址")
    smart_title: Mapped[str | None] = mapped_column(String(256), comment="AI生成的智能标题")
    original_filename: Mapped[str] = mapped_column(String(256), nullable=False, comment="原始文件名")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="原始文件存储路径")
    oss_key: Mapped[str | None] = mapped_column(String(512), comment="OSS对象存储key（OSS直传模式）")
    oss_upload_id: Mapped[str | None] = mapped_column(String(256))
    oss_part_size: Mapped[int | None] = mapped_column(Integer)
    audio_path: Mapped[str | None] = mapped_column(String(512), comment="提取的音频文件路径")
    result_path: Mapped[str | None] = mapped_column(String(512), comment="转写结果文件路径")
    file_size: Mapped[int | None] = mapped_column(BigInteger, comment="文件大小(字节)")
    upload_received_bytes: Mapped[int] = mapped_column(
        BigInteger, default=0, nullable=False, comment="最近一次观察到的上传字节数"
    )
    duration: Mapped[float | None] = mapped_column(Float, comment="音视频时长(秒)")
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus), default=TaskStatus.PENDING, comment="任务状态"
    )
    asr_model: Mapped[str | None] = mapped_column(String(64), comment="使用的ASR模型")
    use_oss: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否使用OSS直传加速")
    error_message: Mapped[str | None] = mapped_column(Text, comment="错误信息")
    alerted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否已发送失败预警邮件")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def to_dict(self) -> dict:
        return {
            "user_no": self.user_no,
            "task_type": self.task_type.value if self.task_type else None,
            "source_url": self.source_url,
            "smart_title": self.smart_title,
            "id": self.id,
            "task_id": self.task_id,
            "original_filename": self.original_filename,
            "file_path": self.file_path,
            "oss_key": self.oss_key,
            "audio_path": self.audio_path,
            "result_path": self.result_path,
            "file_size": self.file_size,
            "upload_received_bytes": self.upload_received_bytes,
            "duration": self.duration,
            "status": self.status.value if self.status else None,
            "asr_model": self.asr_model,
            "use_oss": self.use_oss,
            "oss_resumable": bool(self.oss_upload_id and self.status == TaskStatus.UPLOADING),
            "error_message": self.error_message,
            "alerted": self.alerted,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
