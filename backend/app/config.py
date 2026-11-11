"""应用配置管理模块"""

import os
import re
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote_plus

import yaml
from pydantic import BaseModel, Field


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000


class DatabaseConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 3306
    username: str = "root"
    password: str = ""
    database: str = "y2w"
    pool_size: int = 15
    max_overflow: int = 30

    @property
    def url(self) -> str:
        return (
            f"mysql+pymysql://{self.username}:{quote_plus(self.password)}"
            f"@{self.host}:{self.port}/{self.database}?charset=utf8mb4"
        )


class StorageConfig(BaseModel):
    base_path: str = ""
    max_file_size_mb: int = 5000
    upload_chunk_size_mb: int = Field(default=5, gt=0, le=64)
    upload_chunk_max_retries: int = Field(default=3, ge=0, le=10)
    upload_stale_timeout_seconds: int = Field(default=300, ge=60, le=3600)
    # 直连上传加速：浏览器经家庭宽带 IPv6 直连上传，绕过云服务器带宽
    upload_direct_base: str = ""
    upload_direct_signing_secret: str = ""

    @property
    def direct_upload_enabled(self) -> bool:
        return bool(self.upload_direct_base.strip() and self.upload_direct_signing_secret.strip())

    @property
    def upload_dir(self) -> Path:
        return Path(self.base_path) / "uploads"

    @property
    def audio_dir(self) -> Path:
        return Path(self.base_path) / "audio"

    @property
    def result_dir(self) -> Path:
        return Path(self.base_path) / "results"

    def _today_path(self, base: Path) -> Path:
        today = date.today()
        return base / str(today.year) / f"{today.month:02d}" / f"{today.day:02d}"

    @property
    def dated_upload_dir(self) -> Path:
        return self._today_path(self.upload_dir)

    @property
    def dated_audio_dir(self) -> Path:
        return self._today_path(self.audio_dir)

    @property
    def dated_result_dir(self) -> Path:
        return self._today_path(self.result_dir)

    @property
    def covers_dir(self) -> Path:
        return Path(self.base_path) / "documents" / "covers"

    @property
    def feedback_dir(self) -> Path:
        return Path(self.base_path) / "feedback"

    def ensure_dirs(self):
        """确保所有存储目录存在"""
        for d in [self.upload_dir, self.audio_dir, self.result_dir, self.covers_dir, self.feedback_dir]:
            d.mkdir(parents=True, exist_ok=True)


class ASRConfig(BaseModel):
    """豆包 ASR 配置"""
    app_id: str = ""
    access_token: str = ""
    resource_id: str = "volc.seedasr.auc"


class SenseVoiceConfig(BaseModel):
    """SenseVoice ASR 配置（本地部署）"""
    model_path: str = "iic/SenseVoiceSmall"
    device: str = "cuda:0"


class LLMProviderConfig(BaseModel):
    api_base: str = ""
    api_key: str = ""
    model: str = ""


class LLMConfig(BaseModel):
    default_provider: str = "deepseek"
    providers: Dict[str, LLMProviderConfig] = {}
    request_timeout_seconds: int = Field(default=300, ge=30, le=1800)
    type_detection_sample_chars: int = Field(default=6000, ge=1500, le=30000)
    optimization_segment_target_chars: int = Field(default=9000, ge=3000, le=20000)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    mimo_thinking_enabled: bool = False

    def get_provider_config(self, provider_key: Optional[str] = None) -> LLMProviderConfig:
        key = provider_key or self.default_provider
        if key not in self.providers:
            raise ValueError(f"LLM provider '{key}' not found in config")
        return self.providers[key]


class FFmpegConfig(BaseModel):
    path: str = "ffmpeg"


class VideoExtractorConfig(BaseModel):
    """视频提取服务配置"""
    cookie_file: str = ""  # Netscape 格式 cookies.txt 文件路径（可选，用于绕过 Bilibili 412 反爬）


class SupportedFormatsConfig(BaseModel):
    video: List[str] = [".mp4", ".avi", ".mkv", ".mov"]
    audio: List[str] = [".mp3", ".wav", ".flac", ".m4a"]

    @property
    def all_extensions(self) -> List[str]:
        return self.video + self.audio


class OSSConfig(BaseModel):
    """阿里云 OSS 对象存储配置（可选）——开启后前端直传 OSS，绕过 VPS 带宽限制"""
    enabled: bool = False
    bucket_name: str = ""
    endpoint: str = ""
    access_key_id: str = ""
    access_key_secret: str = ""

    @property
    def is_configured(self) -> bool:
        return self.enabled and bool(self.access_key_id) and bool(self.access_key_secret)

    @property
    def region(self) -> str:
        """从 endpoint 解析 region，如 oss-cn-hangzhou.aliyuncs.com → oss-cn-hangzhou"""
        if not self.endpoint:
            return ""
        parts = self.endpoint.split(".")
        return parts[0] if parts else ""


class GuestLimitsConfig(BaseModel):
    """游客使用限制配置"""
    enabled: bool = True
    daily_task_limit: int = 1
    max_duration_seconds: int = 600


class UserQuotaConfig(BaseModel):
    """用户月度配额配置"""
    default_monthly_limit_seconds: int = 18000   # 5 小时
    guest_monthly_limit_seconds: int = 3600      # 1 小时


class RateLimitConfig(BaseModel):
    """全局速率限制配置"""
    per_minute: int = 3
    per_hour: int = 30
    per_day: int = 60


class TaskConfig(BaseModel):
    """任务处理配置"""
    max_concurrent: int = Field(default=10, ge=1, le=100, description="最大并发转写任务数")
    max_notes_per_task: int = Field(default=5, ge=1, le=20, description="每个任务最多笔记数")


class HistoryConfig(BaseModel):
    """阅读历史配置"""
    max_records: int = Field(default=100, ge=1, le=1000)
    preview_size: int = Field(default=8, ge=1, le=20)


class SearchConfig(BaseModel):
    """文档全文搜索配置"""
    enabled: bool = True
    url: str = "http://127.0.0.1:7700"
    api_key: str = ""
    index_name: str = "document_search_v1"
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    task_timeout_ms: int = Field(default=30000, ge=1000, le=300000)
    chunk_size_chars: int = Field(default=3000, ge=500, le=20000)
    chunk_overlap_chars: int = Field(default=200, ge=0, le=2000)
    index_batch_size: int = Field(default=200, ge=10, le=1000)


class AnomalyDetectionConfig(BaseModel):
    """异常检测配置"""
    rapid_task_threshold: int = 5
    rapid_task_window_seconds: int = 60
    mass_register_threshold: int = 10
    mass_register_window_seconds: int = 3600


class CaptchaConfig(BaseModel):
    """阿里云验证码2.0 配置"""
    app_key: str = ""         # 身份标（控制台获取）
    scene_id: str = ""        # 场景ID
    endpoint: str = "captcha.cn-shanghai.aliyuncs.com"


class EmailConfig(BaseModel):
    """邮件告警配置"""
    enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    to_addrs: str = ""


class FeedbackConfig(BaseModel):
    """用户反馈配置"""
    admin_wechat: str = ""
    max_attachments: int = 3
    max_attachment_mb: int = 5


class SMSConfig(BaseModel):
    """短信服务配置（阿里云短信）"""
    enabled: bool = False
    access_key_id: str = ""
    access_key_secret: str = ""
    sign_name: str = ""
    template_code: str = ""


class TopAccountConfig(BaseModel):
    """TOP 超级管理员初始账号"""
    username: str = ""
    password: str = ""


class LoggingConfig(BaseModel):
    """日志配置"""
    log_dir: str = r"D:\d-work\data\logs\y2w"
    level: str = "INFO"
    max_size_mb: int = 10  # 单个日志文件最大大小（MB）
    backup_count: int = 5  # 保留的日志文件数量

    @property
    def log_path(self) -> Path:
        """根据服务端口生成日志文件路径（按日期分目录），避免多实例写同一文件"""
        port = _get_server_port()
        today = date.today()
        filename = f"app_{port}.log"
        return Path(self.log_dir) / str(today.year) / f"{today.month:02d}" / f"{today.day:02d}" / filename


class AppConfig(BaseModel):
    server: ServerConfig = ServerConfig()
    database: DatabaseConfig = DatabaseConfig()
    storage: StorageConfig = StorageConfig()
    asr: ASRConfig = ASRConfig()
    sensevoice: SenseVoiceConfig = SenseVoiceConfig()
    llm: LLMConfig = LLMConfig()
    ffmpeg: FFmpegConfig = FFmpegConfig()
    video_extractor: VideoExtractorConfig = VideoExtractorConfig()
    supported_formats: SupportedFormatsConfig = SupportedFormatsConfig()
    oss: OSSConfig = OSSConfig()
    guest_limits: GuestLimitsConfig = GuestLimitsConfig()
    user_quota: UserQuotaConfig = UserQuotaConfig()
    rate_limit: RateLimitConfig = RateLimitConfig()
    task: TaskConfig = TaskConfig()
    history: HistoryConfig = HistoryConfig()
    search: SearchConfig = SearchConfig()
    anomaly_detection: AnomalyDetectionConfig = AnomalyDetectionConfig()
    email: EmailConfig = EmailConfig()
    feedback: FeedbackConfig = FeedbackConfig()
    sms: SMSConfig = SMSConfig()
    captcha: CaptchaConfig = CaptchaConfig()
    top_account: TopAccountConfig = TopAccountConfig()
    logging: LoggingConfig = LoggingConfig()


def _get_server_port() -> int:
    """获取服务端口（优先从环境变量读取，支持多实例部署）"""
    return int(os.environ.get("Y2W_SERVER_PORT", settings.server.port))


def _load_env_file(env_path: Optional[str] = None) -> None:
    """加载 .env 文件到环境变量（不覆盖已存在的环境变量）"""
    if env_path is None:
        # 默认查找与 config.yaml 同目录的 .env 文件
        config_dir = Path(os.environ.get("Y2W_CONFIG", "config.yaml")).parent
        candidates = [
            config_dir / ".env",
            Path(__file__).resolve().parent.parent / ".env",  # backend/.env
            Path.cwd() / ".env",
        ]
    else:
        candidates = [Path(env_path)]

    for candidate in candidates:
        if candidate.exists():
            with open(candidate, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    # 移除可选的引号包裹
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                        value = value[1:-1]
                    # 不覆盖已存在的环境变量（系统环境变量优先）
                    if key and key not in os.environ:
                        os.environ[key] = value
            break


def _resolve_env_vars(data):
    """递归解析数据中的 ${ENV_VAR} 或 ${ENV_VAR:default} 占位符，替换为环境变量值"""
    pattern = re.compile(r"\$\{(\w+)(?::([^}]*))?\}")

    if isinstance(data, dict):
        return {k: _resolve_env_vars(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [_resolve_env_vars(item) for item in data]
    elif isinstance(data, str):
        # 处理字符串中可能包含的 ${...} 或 ${...:default} 引用
        def replacer(match):
            var_name = match.group(1)
            default_value = match.group(2)  # 可能为 None
            value = os.environ.get(var_name)
            if value is None:
                if default_value is not None:
                    return default_value  # 使用默认值
                print(f"[警告] 环境变量 {var_name} 未设置")
                return match.group(0)  # 未找到且无默认值则保留原值
            return value

        return pattern.sub(replacer, data)
    return data


def load_config(config_path: Optional[str] = None) -> AppConfig:
    """加载配置文件（支持 .env 环境变量和 ${...} 占位符替换）"""
    # 1. 先加载 .env 文件到环境变量
    _load_env_file()

    if config_path is None:
        config_path = os.environ.get("Y2W_CONFIG", "config.yaml")

    config_file = Path(config_path)
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        # 2. 解析 ${...} 占位符，替换为环境变量值
        data = _resolve_env_vars(data)
        return AppConfig(**data)

    return AppConfig()


# 全局配置实例
settings = load_config()
