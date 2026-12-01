"""Y2W AI 工具站 - FastAPI 主应用入口"""

import asyncio
import logging
import re
import time
import uuid
from datetime import date, datetime
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse, Response, JSONResponse

from app.config import settings
from app.database import init_db
from app.exceptions import BusinessException, safe_error_hint
from app.routers.task_router import router as task_router
from app.routers.auth_router import router as auth_router
from app.routers.user_router import router as user_router
from app.routers.document_router import router as document_router
from app.routers.note_router import router as note_router
from app.routers.asr import router as asr_router
from app.routers.feedback_router import router as feedback_router
from app.routers.reading_history_router import router as reading_history_router
from app.routers.agent_router import router as agent_router

# 配置日志（控制台 + 文件持久化）
log_level = getattr(logging, settings.logging.level.upper(), logging.INFO)
log_format = "%(asctime)s [%(levelname)s] [%(request_id)s user=%(user_no)s] %(name)s: %(message)s"


class DailyRotatingFileHandler(logging.Handler):
    """按日期自动切换日志文件的 handler，同一天内按文件大小滚动备份"""

    def __init__(self, log_dir: str, port: int, max_bytes: int, backup_count: int, encoding: str = "utf-8"):
        super().__init__()
        self._log_dir = log_dir
        self._port = port
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        self._encoding = encoding
        self._current_date: date | None = None
        self._stream = None
        self._rollover()

    def _get_log_path(self, d: date) -> Path:
        return Path(self._log_dir) / str(d.year) / f"{d.month:02d}" / f"{d.day:02d}" / f"app_{self._port}.log"

    def _rollover(self):
        today = date.today()
        if today == self._current_date and self._stream is not None:
            return
        if self._stream:
            self._stream.close()
        log_path = self._get_log_path(today)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = open(log_path, "a", encoding=self._encoding)
        self._current_date = today

    def _size_rollover(self):
        """同一天内文件过大时滚动备份"""
        if self._stream is None:
            return
        try:
            if self._stream.tell() < self._max_bytes:
                return
        except (ValueError, OSError):
            return
        self._stream.close()
        log_path = self._get_log_path(self._current_date)
        for i in range(self._backup_count, 0, -1):
            src = log_path.with_suffix(f".log.{i}" if i > 1 else ".log.1") if i > 1 else log_path.with_suffix(".log.1")
            dst = log_path.with_suffix(f".log.{i + 1}")
            if src.exists():
                if dst.exists():
                    dst.unlink()
                src.rename(dst)
        # 当前文件 → .1
        backup1 = log_path.with_suffix(".log.1")
        if backup1.exists():
            backup1.unlink()
        log_path.rename(backup1)
        self._stream = open(log_path, "a", encoding=self._encoding)

    def emit(self, record):
        try:
            self._rollover()
            self._size_rollover()
            msg = self.format(record)
            self._stream.write(msg + "\n")
            self._stream.flush()
        except Exception:
            self.handleError(record)

    def close(self):
        if self._stream:
            self._stream.close()
        super().close()


# 确保日志目录存在，日志文件按端口隔离、按日期分目录
log_file = settings.logging.log_path
log_file.parent.mkdir(parents=True, exist_ok=True)

handlers = [
    logging.StreamHandler(),  # 控制台输出
    DailyRotatingFileHandler(  # 按日期自动切换 + 同日大小滚动
        log_dir=settings.logging.log_dir,
        port=settings.server.port,
        max_bytes=settings.logging.max_size_mb * 1024 * 1024,
        backup_count=settings.logging.backup_count,
        encoding="utf-8",
    ),
]

_formatter = logging.Formatter(log_format, defaults={"request_id": "-", "user_no": "-"})
for h in handlers:
    h.setFormatter(_formatter)
logging.basicConfig(
    level=log_level,
    handlers=handlers,
)

# 注册请求上下文过滤器（自动注入 request_id + user_no）
# 必须加到每个 handler 上，而非 root logger — child logger 不继承 root 的 filters
from app.logging_context import RequestContextFilter
_ctx_filter = RequestContextFilter()
for h in handlers:
    h.addFilter(_ctx_filter)

logger = logging.getLogger(__name__)

# 启动横幅 - 醒目标记每次重启
_banner = [
    "╔══════════════════════════════════════════════╗",
    "║            Y2W  AI 工具站 启动               ║",
    "║                                             ║",
    "╚══════════════════════════════════════════════╝",
]
for line in _banner:
    logger.info(line)

logger.info(f"日志文件: {log_file}")

# 检测运行模式：cwd 为 release/packages/<version>/backend 则是生产版本包
_release_version = None
_cwd_parts = Path.cwd().parts
if "packages" in _cwd_parts and "release" in _cwd_parts:
    try:
        _pkg_idx = _cwd_parts.index("packages")
        if _pkg_idx + 1 < len(_cwd_parts):
            _release_version = _cwd_parts[_pkg_idx + 1]
    except (ValueError, IndexError):
        pass

if _release_version:
    logger.info(f"运行模式: 生产环境（发布版本: {_release_version}）")
else:
    logger.info("运行模式: 开发环境（从源码运行）")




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

    # 启动时清理卡住的任务（服务异常停机遗留）
    from app.tasks.stale_cleanup_task import cleanup_stale_tasks_on_startup
    try:
        cleanup_stale_tasks_on_startup()
    except Exception as e:
        logger.error(f"Failed to cleanup stale tasks on startup: {e}")

    # 预加载 SenseVoice 模型（后台线程，不阻塞事件循环）
    from app.services.sensevoice_service import preload_model
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, preload_model)
    logger.info("SenseVoice 模型预加载已启动（后台线程）")

    # 启动定时任务调度器（过期清理 + 失败预警等）
    from app.tasks import start_scheduler
    scheduler_tasks = await start_scheduler()

    yield

    # 关闭时
    for t in scheduler_tasks:
        t.cancel()
    logger.info("Y2W AI 工具站已关闭")


app = FastAPI(
    title="Y2W AI 工具站",
    description="音视频转文字 API，支持火山引擎 ASR + AI 大模型文本优化",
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

# —— 请求日志中间件 ——
from app.logging_context import request_id_var, user_no_var

@app.middleware("http")
async def access_log_middleware(request: Request, call_next):
    path = request.url.path
    # 跳过静态资源和健康检查，减少日志噪音
    if path.startswith("/assets") or path == "/api/health":
        return await call_next(request)

    # 生成请求编号（8位短UUID）并写入上下文
    req_id = uuid.uuid4().hex[:8]
    request_id_var.set(req_id)
    user_no_var.set("-")  # 默认未认证

    method = request.method
    client = request.client.host if request.client else "unknown"
    start = time.perf_counter()

    response = await call_next(request)

    elapsed_ms = (time.perf_counter() - start) * 1000
    status = response.status_code
    level = logging.WARNING if status >= 400 else logging.INFO
    logger.log(level, f"{method} {path} -> {status} ({elapsed_ms:.0f}ms) [{client}]")

    return response

# —— 全局异常处理器 ——
# 业务异常：消息直接返回给前端展示
@app.exception_handler(BusinessException)
async def business_exception_handler(request: Request, exc: BusinessException):
    logger.warning(f"BusinessException: {request.method} {request.url.path} -> {exc.status_code}, {exc.message}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message},
    )


# HTTP 异常：记录请求路径和状态码
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    logger.warning(f"HTTPException: {request.method} {request.url.path} -> {exc.status_code}, {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


# 未预期的系统异常：日志记录完整堆栈，前端仅返回通用提示
@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {request.method} {request.url.path} -> {type(exc).__name__}: {exc}", exc_info=True)
    # detail 带上异常类名：过去只有一句"处理异常，请稍后重试"，用户和 agent
    # 都无从判断方向，只能去翻日志。堆栈不进响应体（safe_error_hint 已脱敏）。
    return JSONResponse(
        status_code=500,
        content={"detail": safe_error_hint(exc)},
    )


# 注册路由
app.include_router(task_router)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(document_router)
app.include_router(note_router)
app.include_router(asr_router, prefix="/api/asr", tags=["ASR"])
app.include_router(feedback_router)
app.include_router(reading_history_router)
app.include_router(agent_router)


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt():
    return """User-agent: *
Allow: /
Sitemap: https://www.ai-y2w.com/sitemap.xml"""


@app.get("/sitemap.xml", response_class=Response)
async def sitemap_xml():
    content = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://www.ai-y2w.com/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>"""
    return Response(content=content, media_type="application/xml")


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

_CRAWLER_PATTERN = re.compile(
    r"bot|spider|crawler|slurp|bingpreview|baidu|google|duckduck|"
    r"facebookexternalhit|twitterbot|linkedinbot|whatsapp",
    re.IGNORECASE,
)

if _frontend_dist.is_dir() and any(_frontend_dist.iterdir()):

    # 带哈希的静态资源 — 长期缓存（文件名含哈希，更新后自动失效）
    class _AssetsStaticFiles(StaticFiles):
        async def __call__(self, scope, receive, send):
            async def send_with_cache(message):
                if message["type"] == "http.response.start":
                    headers = dict(message.get("headers", []))
                    headers[b"cache-control"] = b"public, max-age=31536000, immutable"
                    message["headers"] = list(headers.items())
                await send(message)
            await super().__call__(scope, receive, send_with_cache)

    app.mount("/assets", _AssetsStaticFiles(directory=str(_frontend_dist / "assets")), name="assets")

    @app.get("/{path:path}")
    async def serve_frontend(path: str, request: Request):
        """SPA fallback —— 爬虫访问根路径时返回静态着陆页"""
        user_agent = request.headers.get("user-agent", "")

        # 爬虫访问根路径 → 返回包含 SEO 内容的静态着陆页
        if path == "" and _CRAWLER_PATTERN.search(user_agent):
            landing = _frontend_dist / "landing.html"
            if landing.is_file():
                resp = FileResponse(str(landing))
                resp.headers["Cache-Control"] = "no-cache"
                return resp

        file = _frontend_dist / path
        resp = None
        if file.is_file() and not path.startswith("api"):
            resp = FileResponse(str(file))
        else:
            resp = FileResponse(str(_frontend_dist / "index.html"))

        # index.html 短缓存（5分钟），部署后 5 分钟内所有用户自动获得新版本
        resp.headers["Cache-Control"] = "public, max-age=300"
        return resp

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
