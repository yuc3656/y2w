"""ASR 模型管理接口"""

import logging
from fastapi import APIRouter

logger = logging.getLogger(__name__)

router = APIRouter()

# 可用的 ASR 模型列表（enabled=False 的模型不会显示给用户，也不会加载）
ASR_MODELS = [
    {
        "id": "sensevoice",
        "name": "y2w ASR (额度消耗倍率×0.1)",
        "has_timestamp": True,
        "quota_multiplier": 0.1,
        "description": "本地部署，长音频支持，额度消耗低",
        "enabled": True,
    },
    {
        "id": "doubao_v2",
        "name": "豆包 ASR (额度消耗倍率×1.0)",
        "has_timestamp": True,
        "quota_multiplier": 1.0,
        "description": "火山引擎大模型录音文件识别，支持时间戳和分句",
        "enabled": True,
    },
    {
        "id": "faster_whisper",
        "name": "Faster-Whisper ASR (额度消耗倍率×0.1)",
        "has_timestamp": True,
        "quota_multiplier": 0.1,
        "description": "本地部署，支持词级时间戳，多语言",
        "enabled": False,
    },
]


@router.get("/models")
async def get_asr_models():
    """获取可用的 ASR 模型列表"""
    logger.info("获取ASR模型列表")
    return [m for m in ASR_MODELS if m.get("enabled", True)]
