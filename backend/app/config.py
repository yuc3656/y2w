"""应用配置管理模块"""

import os
import re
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
    pool_size: int = 5
    max_overflow: int = 10

    @property
    def url(self) -> str:
        return (
            f"mysql+pymysql://{self.username}:{quote_plus(self.password)}"
            f"@{self.host}:{self.port}/{self.database}?charset=utf8mb4"
        )


class StorageConfig(BaseModel):
    base_path: str = ""
    max_file_size_mb: int = 500

    @property
    def upload_dir(self) -> Path:
        return Path(self.base_path) / "uploads"

    @property
    def audio_dir(self) -> Path:
        return Path(self.base_path) / "audio"

    @property
    def result_dir(self) -> Path:
        return Path(self.base_path) / "results"

    def ensure_dirs(self):
        """确保所有存储目录存在"""
        for d in [self.upload_dir, self.audio_dir, self.result_dir]:
            d.mkdir(parents=True, exist_ok=True)


class ASRModelConfig(BaseModel):
    name: str = ""
    provider: str = "volcengine"
    app_id: str = ""
    access_token: str = ""
    # 资源 ID，豆包v2=volc.seedasr.auc，大模型标准版=volc.bigasr.auc，闲时版=volc.bigasr.idle
    resource_id: str = "volc.seedasr.auc"


class ASRConfig(BaseModel):
    default_model: str = "doubao_v2"
    models: Dict[str, ASRModelConfig] = {}

    def get_model_config(self, model_key: Optional[str] = None) -> ASRModelConfig:
        key = model_key or self.default_model
        if key not in self.models:
            raise ValueError(f"ASR model '{key}' not found in config")
        return self.models[key]


class LLMProviderConfig(BaseModel):
    api_base: str = ""
    api_key: str = ""
    model: str = ""


class LLMConfig(BaseModel):
    default_provider: str = "deepseek"
    providers: Dict[str, LLMProviderConfig] = {}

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


class AppConfig(BaseModel):
    server: ServerConfig = ServerConfig()
    database: DatabaseConfig = DatabaseConfig()
    storage: StorageConfig = StorageConfig()
    asr: ASRConfig = ASRConfig()
    llm: LLMConfig = LLMConfig()
    ffmpeg: FFmpegConfig = FFmpegConfig()
    video_extractor: VideoExtractorConfig = VideoExtractorConfig()
    supported_formats: SupportedFormatsConfig = SupportedFormatsConfig()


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
    """递归解析数据中的 ${ENV_VAR} 占位符，替换为环境变量值"""
    pattern = re.compile(r"\$\{(\w+)\}")

    if isinstance(data, dict):
        return {k: _resolve_env_vars(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [_resolve_env_vars(item) for item in data]
    elif isinstance(data, str):
        # 处理字符串中可能包含的 ${...} 引用
        def replacer(match):
            var_name = match.group(1)
            value = os.environ.get(var_name)
            if value is None:
                print(f"[警告] 环境变量 {var_name} 未设置")
                return match.group(0)  # 未找到则保留原值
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
