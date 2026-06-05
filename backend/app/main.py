"""Y2W AI 工具站 - FastAPI 主应用入口"""

import logging
from logging.handlers import RotatingFileHandler
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.config import settings
from app.database import init_db
from app.routers.task_router import router as task_router
from app.routers.auth_router import router as auth_router
from app.routers.user_router import router as user_router

# 配置日志（控制台 + 文件持久化）
log_level = getattr(logging, settings.logging.level.upper(), logging.INFO)
log_format = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

# 确保日志目录存在，日志文件按端口隔离
log_dir = Path(settings.logging.log_dir)
log_dir.mkdir(parents=True, exist_ok=True)
log_file = settings.logging.log_path

handlers = [
    logging.StreamHandler(),  # 控制台输出
    RotatingFileHandler(  # 文件持久化（自动滚动）
        str(log_file),
        maxBytes=settings.logging.max_size_mb * 1024 * 1024,
        backupCount=settings.logging.backup_count,
        encoding="utf-8",
    ),
]

logging.basicConfig(
    level=log_level,
    format=log_format,
    handlers=handlers,
)
logger = logging.getLogger(__name__)
logger.info(f"日志文件: {log_file}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时
    logger.info("Y2W AI 工具站启动中...")

    # 确保存储目录存在
    settings.storage.ensure_dirs()
    logger.info(f"存储目录: {settings.storage.base_path}")

    # 初始化数据库
    try:
        init_db()
        logger.info("数据库初始化完成")
    except Exception as e:
        logger.error(f"数据库初始化失败: {e}")
        logger.warning("请检查数据库连接配置")

    logger.info(f"ASR 模型: 豆包录音文件识别模型2.0 (resource_id={settings.asr.resource_id})")
    logger.info(f"默认 LLM 服务: {settings.llm.default_provider}")

    yield

    # 关闭时
    logger.info("Y2W AI 工具站已关闭")


app = FastAPI(
    title="Y2W AI 工具站",
    description="音视频转文字 API，支持火山引擎 ASR + DeepSeek 文本优化",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS 配置（允许前端访问）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 内网使用，不限制来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(task_router)
app.include_router(auth_router)
app.include_router(user_router)


@app.get("/api/health", tags=["健康检查"])
async def health_check():
    """API 健康检查"""
    return {
        "name": "Y2W AI 工具站",
        "version": "0.1.0",
        "status": "running",
        "asr_model": "豆包录音文件识别模型2.0",
        "default_llm_provider": settings.llm.default_provider,
    }


# —— 生产模式：挂载前端静态文件 ——
# 开发模式由 vite dev server 提供，不需要此挂载
_frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _frontend_dist.is_dir() and any(_frontend_dist.iterdir()):
    app.mount("/assets", StaticFiles(directory=str(_frontend_dist / "assets")), name="assets")

    @app.get("/{path:path}")
    async def serve_frontend(path: str):
        """SPA fallback：所有非 /api 路径返回 index.html"""
        file = _frontend_dist / path
        if file.is_file() and not path.startswith("api"):
            return FileResponse(str(file))
        return FileResponse(str(_frontend_dist / "index.html"))

    logger.info(f"生产模式：前端静态文件挂载于 {_frontend_dist}")
else:
    logger.info("开发模式：前端由 vite dev server 提供")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.server.host,
        port=settings.server.port,
        reload=True,
    )
