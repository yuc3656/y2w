"""应用配置管理模块"""

import os
import re
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote_plus

import yaml
from pydantic import BaseModel, Field, field_validator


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


class ArchiveConfig(BaseModel):
    enabled: bool = False
    root: str = ""
    disk_id: str = ""
    hour: int = Field(default=4, ge=0, le=23)
    keep_days: int = Field(default=7, ge=1)
    reserve_mb: int = Field(default=1024, ge=0)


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
    index_poll_seconds: float = Field(default=1, ge=0.1, le=60)
    index_retry_max_seconds: int = Field(default=300, ge=1, le=3600)
    # 语义检索通道：与关键词通道在 Meili 内加权融合
    hybrid_enabled: bool = False
    semantic_ratio: float = Field(default=0.7, ge=0.0, le=1.0)
    # 语义检索时只取最相关的前 N 条候选。向量近邻总会返回 top-K，
    # 若直接用 Meili 的 totalHits，用户会看到"全库命中"这种假总数。
    # 实测 34,858 篇文档下，semanticRatio=0.7 时 totalHits 会变成 3.4 万。
    hybrid_candidates: int = Field(default=50, ge=10, le=500)
    # 可选：相对 top1 的分数阈值。实测 Meili 的 rankingScore 分布很扁平
    # （前 10 名 0.773→0.734），相对阈值在不同查询上表现不一致，故默认关闭。
    hybrid_score_cutoff: float = Field(default=0.0, ge=0.0, le=1.0)


class EmbeddingConfig(BaseModel):
    """文本向量化（embedding）配置

    dimensions 必须与所选模型的实测维度一致（用 app/scripts/check_embedding.py 测量），
    因为 Meili 的 embedder 按固定维度建索引，维度不符会写入失败。
    """
    enabled: bool = False
    provider: str = "ark"                    # ark / local
    endpoint: str = "multimodal"             # ark 下：text（支持批量）/ multimodal（逐条）
    model: str = ""
    api_base: str = "https://ark.cn-beijing.volces.com/api/v3"
    api_key: str = ""
    dimensions: int = Field(default=2048, ge=1, le=8192)
    batch_size: int = Field(default=16, ge=1, le=128, description="text 端点单次请求最多几条")
    concurrency: int = Field(default=8, ge=1, le=32, description="multimodal 端点并发数")
    timeout_seconds: int = Field(default=30, ge=5, le=300)
    max_chars_per_chunk: int = Field(default=800, ge=100, le=8000)
    cache_enabled: bool = True
    # local provider（fastembed/onnxruntime，离线）
    local_model: str = ""

    @field_validator(
        "provider", "endpoint", "model", "api_base", "api_key", "local_model",
        mode="before",
    )
    @classmethod
    def _blank_unresolved_placeholder(cls, value):
        """环境变量未设置时，config.yaml 里的 ${...} 会原样保留。

        对本节必须视为空值：否则模型名会变成字面量 "${Y2W_EMBEDDING_MODEL}"，
        既污染缓存键，又会让"已启用"判断在缺 Key 时误判。
        """
        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
            return ""
        return value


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


class AgentLimitsConfig(BaseModel):
    """站内助手的预算与频控（对应设计文档 3.6 的参数表）

    三档角色：游客 / 正式用户 / admin+top。token 预算是软上限——超了只降级
    （历史轮数减半、工具轮次减到 2），不硬失败，避免体感突然崩掉。
    """
    guest_daily_messages: int = Field(default=10, ge=1)
    user_daily_messages: int = Field(default=30, ge=1)
    staff_daily_messages: int = Field(default=200, ge=1)
    guest_per_minute: int = Field(default=2, ge=1)
    user_per_minute: int = Field(default=4, ge=1)
    staff_per_minute: int = Field(default=10, ge=1)
    guest_max_input_chars: int = Field(default=500, ge=50)
    user_max_input_chars: int = Field(default=1000, ge=50)
    staff_max_input_chars: int = Field(default=2000, ge=50)
    guest_max_tool_rounds: int = Field(default=3, ge=1, le=20)
    user_max_tool_rounds: int = Field(default=5, ge=1, le=20)
    staff_max_tool_rounds: int = Field(default=8, ge=1, le=20)
    guest_max_tool_result_chars: int = Field(default=3000, ge=200)
    user_max_tool_result_chars: int = Field(default=4000, ge=200)
    staff_max_tool_result_chars: int = Field(default=6000, ge=200)
    guest_history_turns: int = Field(default=4, ge=0, le=50)
    user_history_turns: int = Field(default=8, ge=0, le=50)
    staff_history_turns: int = Field(default=12, ge=0, le=50)
    guest_daily_tokens: int = Field(default=30000, ge=1000)
    user_daily_tokens: int = Field(default=120000, ge=1000)
    staff_daily_tokens: int = Field(default=500000, ge=1000)
    conversation_ttl_seconds: int = Field(default=7200, ge=300)
    max_output_tokens: int = Field(default=1200, ge=200, le=8000)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)


class AgentConfig(BaseModel):
    """站内悬浮助手配置

    LLM 凭证可以**独立于 `llm.providers`**：`api_key` / `api_base` 填了就用这套，
    留空才回落到 `llm.providers[provider]`。独立凭证的意义是能把助手的 token
    消耗在服务商后台单独看到，不与转写优化混在一起计费。
    """
    enabled: bool = False
    provider: str = "deepseek"     # 复用 llm.providers 里的同名配置
    model: str = ""                # 留空则用该 provider 的默认模型
    api_base: str = ""             # 留空则用该 provider 的 api_base
    api_key: str = ""              # 留空则用该 provider 的 api_key
    stream: bool = True
    limits: AgentLimitsConfig = AgentLimitsConfig()

    @field_validator("provider", "model", "api_base", "api_key", mode="before")
    @classmethod
    def _blank_unresolved_placeholder(cls, value):
        """环境变量未设置时 config.yaml 里的 ${...} 会原样保留，这里统一视为空值。"""
        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
            return ""
        return value


class DiagnosisConfig(BaseModel):
    """任务诊断（agent 的 diagnose_task 工具）配置"""
    # admin/top 不脱敏（个人练习项目，便于调试）；普通用户始终脱敏
    redact_for_staff: bool = False
    max_log_lines: int = Field(default=200, ge=10, le=2000)
    max_log_bytes: int = Field(default=32768, ge=1024, le=262144)
    # 判定"长时间等待"的阈值，与 stale_cleanup_task 的 TASK_STALE_THRESHOLD 对齐
    stale_seconds: int = Field(default=60, ge=10, le=3600)
    stuck_minutes: int = Field(default=15, ge=1, le=600)


class AppConfig(BaseModel):
    server: ServerConfig = ServerConfig()
    database: DatabaseConfig = DatabaseConfig()
    storage: StorageConfig = StorageConfig()
    archive: ArchiveConfig = ArchiveConfig()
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
    embedding: EmbeddingConfig = EmbeddingConfig()
    agent: AgentConfig = AgentConfig()
    diagnosis: DiagnosisConfig = DiagnosisConfig()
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
