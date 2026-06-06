# Y2W 实现文档 - Agent v1.0.3.1

> Y2W（音/视频 To 文字）个人 AI 工具站，v1.0.3.1 在 v1.0.3（账号体系+智能标题+全局UI）基础上新增异步上传任务、Cookie端口隔离、双端口部署模式、系统日志持久化，并完成多项 UI 修复与优化。

---

## 一、项目概述

Y2W 是一个音视频转文字工具站，支持两种输入方式：

1. **文件上传**：用户上传本地音视频文件
2. **网址提取**：用户粘贴视频网页地址（如 Bilibili），系统自动提取音视频

系统自动完成视频提取、音频处理、语音识别转写、LLM 文本优化（含智能标题生成），最终输出可阅读、可导出的文字结果。

本版本（v1.0.3.1）相对 v1.0.3 新增/改进：
- **异步上传任务**：两阶段上传（init + file），64KB chunk 流式写入，XHR 进度追踪
- **任务取消**：支持 uploading/pending/processing 三种状态的取消
- **Cookie 端口隔离**：Cookie 名称带端口后缀，避免开发/生产环境冲突
- **双端口部署模式**：生产 3000（前后端同端口），开发 8001/3001 独立运行
- **系统日志持久化**：RotatingFileHandler 按端口隔离、自动滚动
- **UI 优化**：毛玻璃效果全局覆盖，状态标签紧凑化，修复多项表格/固定列问题

---

## 二、系统架构

```
┌──────────────────┐       ┌──────────────────────┐       ┌───────────────────┐
│   Vue 3 前端      │ ────► │  FastAPI 后端 API      │ ────► │  火山引擎 ASR      │
│  (Vite :3001 开发) │ ◄──── │    (:8001 开发)       │ ◄──── │  豆包2.0 大模型    │
│  (同端口3000 生产)  │       │    (:3000 生产)       │       └───────────────────┘
└──────────────────┘       └──────────────────────┘
                                  │          ▲
                           ┌──────┘          │
                           ▼                 │
                    ┌─────────────┐   ┌──────────────┐
                    │   FFmpeg    │   │  DeepSeek    │
                    │  音频提取    │   │  文本优化     │
                    └─────────────┘   │  标题生成     │
                           │         └──────────────┘
                 ┌─────────┴─────────┐
                 │                   │
           ┌─────┴─────┐     ┌───────┴───────┐
           │  本地存储   │     │    MySQL      │
           │ 文件持久化  │     │  元数据管理    │
           │            │     │  用户/会话     │
           └───────────┘     └───────────────┘
                           │
                    ┌──────┴──────┐
                    │   yt-dlp    │
                    │ 视频网址提取 │
                    └─────────────┘
```

### 技术栈

| 层级 | 技术选型 | 版本/说明 |
|------|----------|-----------|
| 前端 | Vue 3 + Vite + Element Plus | Vite 6.x, Element Plus 2.x |
| 后端 | Python 3.14 + FastAPI | Uvicorn ASGI 服务器 |
| 语音识别 | 火山引擎 ASR | 豆包录音文件识别模型2.0（API v3） |
| 文本优化 | DeepSeek | deepseek-v4-pro |
| 音频处理 | FFmpeg 8.1.1 | 视频提取音频、格式转换 |
| 视频提取 | yt-dlp | 从视频网站提取音视频（支持 Bilibili） |
| 数据库 | MySQL 8.x | SQLAlchemy ORM + PyMySQL |
| 文件存储 | 本地磁盘 | 默认由环境变量 `Y2W_STORAGE_BASE_PATH` 指定 |
| 认证 | bcrypt + Cookie | 密码哈希 + HttpOnly Cookie Token |

---

## 三、核心工作流程

### 3.1 端到端流程

```
用户输入 ──┬── 上传文件 ──► init API → UPLOADING 状态 → XHR 流式上传 → PENDING
           │                                                              │
           └── 粘贴网址 ──► URL 校验 → 创建 PENDING 占位任务                │
                                                                          ▼
                                                              网址类型？───┬─── 上传类型？
                                                                 │              │
                                                                 ▼              │
                                                          yt-dlp 提取视频        │
                                                          (携带 cookies 反爬)    │
                                                                 │              │
                                                                 └──────┬───────┘
                                                                        ▼
                                                              视频文件？───┬─── 音频文件？
                                                                 │              │
                                                                 ▼              ▼
                                                          FFmpeg 提取音频    非 wav 格式？
                                                          (pcm_s16le,       ├── 是：FFmpeg 转换
                                                           16kHz, 单声道)    └── 否：直接使用
                                                                 │              │
                                                                 └──────┬───────┘
                                                                        ▼
                                                                  获取音视频时长
                                                                        │
                                                                        ▼
                                                               火山引擎 ASR 转写
                                                            (base64 编码提交 + 轮询)
                                                                        │
                                                                        ▼
                                                              LLM 智能标题生成
                                                            (非关键步骤，失败不阻塞)
                                                                        │
                                                                        ▼
                                                              DeepSeek 文本优化
                                                            (非关键步骤，失败不阻塞)
                                                                        │
                                                                        ▼
                                                              保存结果文件
                                                          (txt/srt/md/json/optimized)
                                                                        │
                                                                        ▼
                                                              更新任务状态为 completed
```

### 3.2 异步任务机制

上传/网址提交接口同步返回 `task_id`，转写处理通过 FastAPI `BackgroundTasks` 异步执行：

1. **POST /api/tasks/upload/init** — 创建 UPLOADING 状态任务，立即返回 task_id（v1.0.3.1 新增两步上传）
2. **POST /api/tasks/upload/{task_id}/file** — 接收文件内容并提交后台任务（v1.0.3.1 新增）
3. **POST /api/tasks/url** — 校验 URL 格式和支持的网站，创建占位任务记录（status=pending），提交后台任务
4. **后台任务** — 通过 `run_transcribe_task()` 同步入口 + `asyncio.ensure_future()` 启动真正异步任务
5. **前端轮询** — 每 5 秒轮询任务列表/详情接口，检测到处理中的任务时自动刷新，全部完成后停止轮询

> **注意**：FastAPI `BackgroundTasks.add_task()` 传入 `async def` 函数时会被 `await` 而非真正后台执行，需通过同步包装函数 `run_transcribe_task()` + `asyncio.ensure_future()` 实现真正的异步。

### 3.3 任务状态流转

```
UPLOADING ──► PENDING ──► PROCESSING ──► COMPLETED（正常流程）
    │             │             │
    └─────────────┼─────────────┘
                  ▼
               FAILED（含 error_message）
```

---

## 四、v1.0.3.1 新增：异步上传任务

### 4.1 设计动机

v1.0.3 的上传流程是同步的：`POST /api/tasks/upload` 同时处理文件接收和任务创建，前端在上传完成前看不到任何反馈。大文件上传时，用户面对一个没有进度、无法取消、列表中不显示任何信息的空白等待状态，体验差。

v1.0.3.1 将上传流程拆分为两个独立步骤，实现异步上传：

1. **init** — 前端调用 init API，后端创建 UPLOADING 状态的任务并立即返回 task_id。任务立刻出现在列表中，显示"上传中"状态。
2. **file upload** — 前端通过 XHR 异步上传文件内容，浏览器端可获得准确进度回调。

### 4.2 两步上传流程

```
前端                               后端
  │                                  │
  ├── init(filename, file_size) ────►│  创建 UPLOADING 状态任务
  │◄── { task_id, status } ────────┤  立即返回
  │                                  │
  │  刷新任务列表，显示"上传中"         │
  │                                  │
  ├── XHR POST /upload/{id}/file ───►│  64KB chunk 流式写入
  │  xhr.upload.onprogress           │
  │  进度条更新（封顶90%）             │
  │                                  │
  │◄── 200 OK ─────────────────────┤  上传完成 → PENDING
  │  进度跳100%，提交后台转写          │  background_tasks.add_task()
  │                                  │
  │                                  ├── process_transcribe_task()
  │                                  │   ...... → COMPLETED
```

### 4.3 新增 UPLOADING 状态

**TaskStatus 枚举扩展：**

```python
class TaskStatus(str, enum.Enum):
    UPLOADING = "uploading"    # v1.0.3.1 新增
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
```

**数据库自动迁移**：`_ensure_columns_exist()` 检测 `status` 列是否包含 `UPLOADING` 值，缺失时自动 ALTER TABLE 扩展 ENUM。兼容大小写两种风格。

```python
# database.py
if "UPLOADING" not in enum_def.upper():
    if "PENDING" in enum_def:  # 大写风格
        new_enum = "ENUM('UPLOADING','PENDING','PROCESSING','COMPLETED','FAILED')"
    else:  # 小写风格
        new_enum = "ENUM('uploading','pending','processing','completed','failed')"
    cursor.execute(f"ALTER TABLE `transcribe_task` MODIFY COLUMN `status` "
                   f"{new_enum} NOT NULL DEFAULT {default_val}")
```

### 4.4 任务初始化（init_upload_task）

```python
# task_service.py
def init_upload_task(
    db: Session, original_filename: str, file_size: int,
    task_type: TaskType = TaskType.UPLOAD, user_no: Optional[int] = None,
) -> TranscribeTask:
    """
    初始化上传任务（状态为 UPLOADING，文件路径为占位符）
    上传完成后调用 finalize_upload 更新为 PENDING
    """
    task_id = generate_task_id()
    placeholder_path = str(settings.storage.upload_dir / "_uploading" / task_id)
    return create_task(db=db, ..., status=TaskStatus.UPLOADING)
```

### 4.5 文件上传（upload_file_content）

`POST /api/tasks/upload/{task_id}/file` 端点的核心实现：

```python
# task_router.py
with open(file_path, "wb") as f:
    while True:
        chunk = await file.read(65536)  # 64KB chunks
        if not chunk:
            break
        f.write(chunk)

# 上传完成，更新任务为 PENDING
finalize_upload(db, task_id, str(file_path), actual_size)

# 提交后台转写任务
background_tasks.add_task(run_transcribe_task, task_id)
```

**关键设计**：
- 64KB chunk 流式写入，避免大文件占用过多内存
- 上传完成后校验实际文件大小是否超限
- 上传失败时调用 `fail_upload_task()` 标记为 FAILED

### 4.6 前端 XHR 进度追踪

```javascript
// HomeView.vue
const xhr = new XMLHttpRequest()
uploadingTasks[taskId].xhr = xhr

xhr.upload.onprogress = (e) => {
  if (e.lengthComputable) {
    // 封顶90%：XHR进度是浏览器发送量，不是服务器接收量
    // 保留10%给服务器接收确认
    const rawPct = (e.loaded / e.total) * 90
    uploadingTasks[taskId].progress = Math.round(rawPct)
  }
}

xhr.onload = () => {
  if (xhr.status >= 200 && xhr.status < 300) {
    uploadingTasks[taskId].progress = 100    // 成功时跳到100%
    delete uploadingTasks[taskId]
    ElMessage.success('文件上传完成，开始转写')
  } else {
    // 失败处理（后端已标记任务为FAILED）
    ElMessage.error(detail)
  }
}
```

### 4.7 任务取消

`POST /api/tasks/{task_id}/cancel` 支持三种状态的取消：

| 当前状态 | 取消原因 | 前端行为 |
|----------|----------|----------|
| uploading | "用户取消上传" | 先 `xhr.abort()` 再调 cancel API |
| pending | "用户取消任务" | 直接调 cancel API |
| processing | "用户取消转写" | 直接调 cancel API，后台任务检测到 FAILED 后停止 |

**后端取消处理**：`process_transcribe_task()` 在 6 个关键步骤前执行 `db.refresh(task)` + 检查状态是否为 FAILED，确保取消可被及时响应。

```python
# task_service.py - 关键步骤前的取消检测
db.refresh(task)
if task.status == TaskStatus.FAILED:
    logger.info(f"[{task_id}] Task cancelled before audio extraction")
    return
```

**异常处理保护**：转写异常时再次检查状态，已取消的任务不会覆盖错误信息。

### 4.8 前端状态标签 UI

三种进行中状态各有独特的旋转边框效果：

- **上传中**：conic-gradient 进度弧长旋转，进度随 XHR 百分比增长
- **转写中**：毛玻璃旋转边框，1.2s 快速旋转
- **等待中**：淡色毛玻璃旋转边框，3s 缓慢旋转

所有状态标签统一采用紧凑尺寸（2px 6px 内边距、11px 字体、1px 光晕边框），与"已完成"同体积，避免表格行高跳动。

---

## 五、v1.0.3.1 新增：Cookie 端口隔离

### 5.1 问题背景

v1.0.3 中 Cookie 名称为固定值 `y2w_token`，当同时运行开发（端口 8001）和生产（端口 3000）服务时，同一浏览器的两个端口共享同一个 Cookie，导致登录状态互相覆盖。

### 5.2 解决方案

Cookie 名称加入端口后缀：

```python
# auth_router.py
_server_port = _get_server_port()
TOKEN_COOKIE = f"y2w_token_{_server_port}"   # y2w_token_3000 / y2w_token_8001
```

这确保了同一浏览器下开发环境和生产环境的登录状态完全隔离。

---

## 六、v1.0.3.1 新增：双端口部署模式

### 6.1 端口分配

| 环境 | 访问地址 | 说明 | 日志文件 |
|------|---------|------|----------|
| 生产 | `http://localhost:3000` | 前后端同端口（FastAPI 统一服务静态文件 + API） | `app_3000.log` |
| 开发 | 后端 `http://localhost:8001`，前端 `http://localhost:3001` | 前端 vite HMR，后端 --reload | `app_8001.log` |

### 6.2 端口控制机制

双端口模式的核心是**一个环境变量控制三个维度**，`Y2W_SERVER_PORT` 同时决定：

1. **后端监听端口** — uvicorn 启动时读取此环境变量
2. **日志文件名** — `LoggingConfig.log_path` 调用 `_get_server_port()` 生成 `app_{port}.log`
3. **前端代理目标** — vite 开发服务器通过 `VITE_API_PORT` 环境变量指定后端代理目标端口

```
Y2W_SERVER_PORT=8001  →  后端监听 8001 + 日志 app_8001.log
VITE_API_PORT=8001    →  前端 /api 代理 → http://localhost:8001
VITE_DEV_PORT=3001    →  前端开发服务监听 3001
```

### 6.3 生产环境：前后端同端口原理

生产环境**无需单独的前端服务**，FastAPI 后端同时服务前端静态文件和 API：

1. `/api/*` 路径 → 匹配业务路由（认证/任务/用户管理）
2. `/assets/*` 路径 → 返回 Vite 构建资源（JS/CSS/图片）
3. 其他路径 → SPA fallback，返回 `index.html`（Vue Router 在前端处理路由）

**自动检测机制**：`main.py` 启动时检查 `frontend/dist/` 目录是否存在且非空：

```python
# main.py
_frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _frontend_dist.is_dir() and any(_frontend_dist.iterdir()):
    app.mount("/assets", StaticFiles(...), name="assets")
    # SPA fallback route
    logger.info("生产模式：前端静态文件挂载")
else:
    logger.info("开发模式：前端由 vite dev server 提供")
```

### 6.4 启动脚本

**生产环境**（一键部署）：
```powershell
.\deploy.ps1  # 停止旧服务 → 构建前端 → 启动后端（含前端静态） → 健康检查
```

**开发环境**（两个终端）：
```powershell
.\dev-backend.ps1   # 后端端口 8001，--reload
.\dev-frontend.ps1  # 前端端口 3001，vite HMR
```

---

## 七、v1.0.3.1 新增：系统日志持久化

### 7.1 日志配置

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `Y2W_LOG_DIR` | 日志文件目录 | `D:/d-work/data/logs/y2w` |
| `Y2W_LOG_LEVEL` | 日志级别 | `INFO` |

### 7.2 日志特性

- **文件持久化**：日志写入 `app_{port}.log`（如 `app_3000.log`、`app_8001.log`），按端口隔离
- **自动滚动**：单文件超过 10MB 自动滚动（`app_3000.log` → `app_3000.log.1` ...），保留 5 个备份
- **UTF-8 编码**：日志文件使用 UTF-8 编码
- **控制台同步输出**：日志同时打印到终端

### 7.3 实现细节

**端口隔离命名**：

```python
# config.py
class LoggingConfig(BaseModel):
    log_dir: str = "D:\d-work\data\logs\y2w"
    max_size_mb: int = 10
    backup_count: int = 5

    @property
    def log_path(self) -> Path:
        port = _get_server_port()
        return Path(self.log_dir) / f"app_{port}.log"
```

**双通道输出**：

```python
# main.py
handlers = [
    logging.StreamHandler(),                        # 控制台输出
    RotatingFileHandler(                            # 文件持久化
        str(log_file),                              # app_{port}.log
        maxBytes=settings.logging.max_size_mb * 1024 * 1024,
        backupCount=settings.logging.backup_count,
        encoding="utf-8",
    ),
]
logging.basicConfig(level=log_level, format=log_format, handlers=handlers)
```

**目录自动创建**：`main.py` 启动时 `log_dir.mkdir(parents=True, exist_ok=True)`。

**滚动策略**：使用 Python 标准库 `logging.handlers.RotatingFileHandler`，当前日志文件达到 10MB 后自动重命名为 `.1`，旧备份依次递增（`.1` → `.2` → ...），最多保留 5 个。

---

## 八、v1.0.3.1 前端改动汇总

### 8.1 异步上传相关

- 上传流程改为两步异步：init API 快速返回 task_id，文件通过 XHR 异步上传
- XHR 进度追踪封顶 90%（浏览器发送量 ≠ 服务器接收量），`xhr.onload` 后跳到 100%
- 上传中状态显示旋转边框 + 进度弧长（conic-gradient），弧长随进度增长并旋转
- 转写中/等待中状态显示旋转边框毛玻璃标签
- 上传中/等待中任务显示"取消"按钮，取消时同步中止 XHR 请求

### 8.2 表格优化

- 操作列（fixed="right"）冻结列头实色背景修复，防止水平滚动时列头文字重叠穿透
- 表格对齐优化：所有列默认居中，智能标题列数据行左对齐 + 表头居中
- 修复 CSS `!important` 优先级覆盖 Element Plus `align` 属性的问题
- 修复操作列水平滚动时抖动（禁用 fixed-right overlay 的 transition 动画）

### 8.3 毛玻璃效果全局覆盖

Card、Button、Table、MessageBox、Dialog、Dropdown、Tooltip、Pagination、Descriptions、Loading、Message、Input、Select、Upload、Tag、Timeline、Popconfirm 等组件均适配 `backdrop-filter: blur()` 效果。

---

## 九、模块详细设计

### 9.1 项目目录结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 应用入口、生命周期、CORS、日志配置、生产模式静态挂载
│   │   ├── config.py             # 配置管理（Pydantic + YAML + 环境变量 + 日志端口隔离）
│   │   ├── database.py           # 数据库连接、自动建库建表、列迁移（含UPLOADING）、TOP账号、历史迁移
│   │   ├── models/
│   │   │   ├── task.py           # TranscribeTask 模型、TaskStatus(含UPLOADING)/TaskType 枚举
│   │   │   └── user.py           # SysUser / SysUserSession 模型、UserType / UserStatus 枚举
│   │   ├── routers/
│   │   │   ├── task_router.py    # 任务 API（upload/init、upload/file、cancel、url、list、download、delete）
│   │   │   ├── auth_router.py    # 认证 API（captcha、guest、login、register、logout、me、Cookie端口隔离）
│   │   │   └── user_router.py    # 用户管理 API（upgrade、display-name、password、list、type、status）
│   │   └── services/
│   │       ├── task_service.py   # 核心业务流程（init_upload、finalize_upload、fail_upload、取消检测、转写编排）
│   │       ├── audio_service.py  # FFmpeg 音频提取、ffprobe 时长获取
│   │       ├── asr_service.py    # 火山引擎 ASR 语音识别（API v3，base64 提交 + 轮询）
│   │       ├── llm_service.py    # DeepSeek 文本优化、摘要、分段、智能标题生成
│   │       ├── auth_service.py   # 认证业务（游客/注册/登录/会话/转正/改密码/会话数限制）
│   │       ├── auth_utils.py     # bcrypt 密码哈希/验证
│   │       ├── captcha_service.py # 算术验证码生成/验证（内存缓存，5分钟过期）
│   │       └── video_extractor_service.py  # yt-dlp 视频提取 + Chrome Cookie 提取（三级策略）
│   ├── config.yaml               # 运行时配置文件（含 logging 配置段）
│   ├── .env.example              # 环境变量模板（含 Y2W_SERVER_PORT、Y2W_LOG_DIR、Y2W_LOG_LEVEL）
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── main.js               # Vue 应用入口、Element Plus 注册
│   │   ├── App.vue               # 全局布局（顶部导航栏、用户菜单、401事件监听）
│   │   ├── router/index.js       # 路由配置（含登录守卫）
│   │   ├── style.css             # 全局黑绿主题、Design Tokens、Element Plus 深色覆盖、毛玻璃效果
│   │   ├── utils/api.js          # Axios 封装（代理 /api、withCredentials、401 事件分发）
│   │   ├── utils/auth.js         # 全局认证状态管理（reactive 简易状态）
│   │   └── views/
│   │       ├── HomeView.vue      # 首页：两步上传 + XHR进度 + 旋转边框标签 + 取消 + 任务列表
│   │       ├── TaskDetailView.vue # 详情页：结果展示 + 一键复制 + 导出
│   │       ├── LoginView.vue     # 登录/注册页（独立全屏页面）
│   │       └── ProfileView.vue   # 个人主页：基本信息 + 转正 + 改密码 + 用户管理
│   ├── vite.config.js            # Vite 配置（代理 /api → 开发后端端口）
│   └── package.json
├── deploy.ps1                    # 生产部署脚本（前后端同端口 3000）
├── dev-backend.ps1               # 开发后端启动（端口 8001，--reload）
├── dev-frontend.ps1              # 开发前端启动（端口 3001，vite HMR）
└── owner_doc/                    # 项目文档
```

### 9.2 配置管理

配置通过 `backend/config.yaml` 集中管理，使用 Pydantic 模型加载：

```yaml
server:
  host: "0.0.0.0"
  port: ${Y2W_SERVER_PORT}     # v1.0.3.1: 环境变量控制端口

asr:
  app_id: "${Y2W_ASR_APP_ID}"
  access_token: "${Y2W_ASR_ACCESS_TOKEN}"
  resource_id: "volc.seedasr.auc"

llm:
  default_provider: "deepseek"
  providers:
    deepseek:
      api_base: "${Y2W_LLM_DEEPSEEK_API_BASE}"
      api_key: "${Y2W_LLM_DEEPSEEK_API_KEY}"
      model: "deepseek-v4-pro"

logging:                         # v1.0.3.1 新增配置段
  log_dir: "${Y2W_LOG_DIR}"
  level: "${Y2W_LOG_LEVEL}"
  max_size_mb: 10
  backup_count: 5
```

**配置生效机制**：应用启动时一次性加载：
1. 先加载 `.env` 文件到环境变量（不覆盖已存在的）
2. 读取 `config.yaml`，递归解析 `${...}` 占位符替换为环境变量值
3. 用 Pydantic `AppConfig` 模型验证并构建配置对象

### 9.3 数据库设计

应用启动时自动完成：
1. 连接 MySQL，`CREATE DATABASE IF NOT EXISTS y2w`
2. `Base.metadata.create_all()` 自动建表
3. `_ensure_columns_exist()` 自动迁移新增列、修复 ENUM 大小写、添加 UPLOADING 状态值
4. `_init_top_account()` 初始化 TOP 账号
5. `_migrate_legacy_tasks()` 历史数据迁移（NULL user_no → TOP 用户）

**transcribe_task 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT | 客户编号，关联 sys_user |
| task_id | VARCHAR(64) (UNIQUE) | 任务唯一标识，格式 `y2w_{uuid_hex[:16]}` |
| task_type | ENUM('UPLOAD','URL') | 任务类型 |
| source_url | VARCHAR(1024) | URL 来源地址 |
| smart_title | VARCHAR(256) | AI 生成的智能标题 |
| original_filename | VARCHAR(256) | 原始文件名 |
| file_path | VARCHAR(512) | 原始文件存储路径 |
| audio_path | VARCHAR(512) | 提取的音频文件路径 |
| result_path | VARCHAR(512) | 转写结果目录路径 |
| file_size | BIGINT | 文件大小（字节） |
| duration | FLOAT | 音视频时长（秒） |
| status | ENUM('UPLOADING','PENDING','PROCESSING','COMPLETED','FAILED') | 任务状态 |
| asr_model | VARCHAR(64) | 使用的 ASR 模型标识 |
| error_message | TEXT | 错误信息 |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

### 9.4 完整 API 接口清单

**转写任务：**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/upload/init | 初始化上传任务（v1.0.3.1 新增，返回 task_id，状态 UPLOADING） |
| POST | /api/tasks/upload/{task_id}/file | 上传文件内容（v1.0.3.1 新增，64KB chunk 流式写入） |
| POST | /api/tasks/url | 通过视频网址创建转写任务 |
| POST | /api/tasks/{task_id}/cancel | 取消任务（v1.0.3.1 新增，支持 uploading/pending/processing） |
| GET | /api/tasks/list | 获取任务列表（分页+状态筛选+权限隔离） |
| GET | /api/tasks/{task_id} | 获取任务详情（含转写文本，权限检查） |
| GET | /api/tasks/{task_id}/download/{format} | 下载结果（txt/srt/md/json） |
| DELETE | /api/tasks/{task_id} | 删除任务及关联文件（权限检查） |
| GET | /api/health | 健康检查 |

**认证：**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | /api/auth/captcha | 获取算术验证码 |
| POST | /api/auth/guest | 游客访问（创建临时用户） |
| POST | /api/auth/login | 账号密码登录 |
| POST | /api/auth/register | 注册正式用户 |
| POST | /api/auth/logout | 退出登录 |
| GET | /api/auth/me | 获取当前用户信息 |

**用户管理：**

| 方法 | 路径 | 说明 |
|------|------|------|
| PUT | /api/user/upgrade | 游客转正式用户 |
| PUT | /api/user/display-name | 修改显示名 |
| PUT | /api/user/password | 修改密码 |
| GET | /api/user/list | 获取用户列表（管理员/TOP） |
| PUT | /api/user/type | 设置用户类型（仅TOP） |
| PUT | /api/user/status | 禁用/启用用户（管理员/TOP） |

### 9.5 火山引擎 ASR 服务

使用**大模型录音文件识别 API v3**，流程为 HTTP POST 提交 + 轮询查询：

1. **提交任务**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit`
2. **轮询结果**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/query`
   - 状态码：20000000=完成，20000001=处理中，20000002=排队中，20000003=静音
   - 轮询间隔 5 秒，超时 1 小时
3. **结果解析**：从 `result.text` 提取全文，从 `result.utterances` 提取逐句时间戳

**本地文件提交**：通过 `audio.data` 字段传递 base64 编码的音频，HTTPS 提交超时 120 秒。

### 9.6 音频处理服务

- **音频提取**：FFmpeg 将视频/音频转为 WAV 格式（pcm_s16le, 16kHz, 单声道）
- **时长获取**：ffprobe 获取音视频时长
- **Windows 兼容**：使用 `asyncio.to_thread` 在线程池中执行同步 subprocess 调用

### 9.7 LLM 文本优化服务

调用 DeepSeek Chat Completion API，对 ASR 原始文本进行后处理：

- **智能标题**：根据转写内容生成不超过 30 字的摘要标题
- **文本优化**：修正标点、去除重复、润色语句
- **摘要生成**：提取关键信息
- **智能分段**：按语义合理分段

> 所有 LLM 功能为非关键步骤，失败时仅记录警告，不阻塞主流程。

### 9.8 结果文件存储

每个任务完成后，在 `{storage.result_dir}/{task_id}/` 目录下生成：

| 文件 | 说明 |
|------|------|
| transcript.txt | 原始转写纯文本 |
| optimized.txt | LLM 优化后文本 |
| utterances.json | 带时间戳的逐句数据 |
| transcript.srt | SRT 字幕格式 |
| transcript.md | Markdown 格式（含原始+优化文本） |

---

## 十、前端设计

### 10.1 页面结构

| 页面 | 路由 | 功能 |
|------|------|------|
| 登录页 | `/login` | 游客访问 / 账号登录 / 注册（全屏独立页面） |
| 首页 | `/` | 两步上传 + XHR进度 + 网址提取 + 任务列表（含取消） |
| 详情页 | `/task/:taskId` | 任务详情 + 转写结果展示 + 一键复制 + 导出下载 |
| 个人主页 | `/profile` | 基本信息 + 转正 + 改密码 + 用户管理 |

### 10.2 前端认证流程

- **路由守卫**：未登录跳转 `/login`；已登录访问 `/login` 时重定向首页
- **401 事件**：Axios 拦截器监听 401 响应，触发 `auth:unauthorized` 事件
- **Cookie 传递**：`withCredentials: true`
- **全局状态**：`authState`（reactive 简易状态管理）

### 10.3 全局 UI 主题

**黑绿配色 Design Tokens：**

| Token | 值 | 用途 |
|-------|------|------|
| `--y2w-bg` | `#000000` | 页面背景 |
| `--y2w-bg-elevated` | `#1A1A1A` | 提升层背景 |
| `--y2w-bg-card` | `#1E1E1E` | 卡片背景 |
| `--y2w-green` | `#2ADB5C` | 主绿色 |
| `--y2w-green-light` | `#6AE97A` | 亮绿色 |
| `--y2w-green-deep` | `#1FAF48` | 深绿色 |
| `--y2w-green-muted` | `rgba(42,219,92,0.12)` | 柔化绿色 |
| `--y2w-text` | `#D9D9D6` | 正文文字 |
| `--y2w-text-h` | `#FFFFFF` | 高亮文字 |
| `--y2w-text-muted` | `#999999` | 柔化文字 |
| `--y2w-border` | `#333333` | 边框 |

**Element Plus 全局覆盖：** 所有组件适配黑绿主题 + 毛玻璃效果（`backdrop-filter: blur(20px)`）。

**漩涡动画图标：** 全局自定义 SVG 漩涡花瓣图标（4瓣交替绿色/灰色），贯穿 Logo、上传区域、开始按钮、处理中状态、登录页等。

---

## 十一、部署与运行

### 11.1 环境要求

- Python 3.14+
- Node.js 18+
- MySQL 8.x
- FFmpeg

### 11.2 环境变量配置

```bash
# 数据库
Y2W_DB_HOST=127.0.0.1
Y2W_DB_PORT=3306
Y2W_DB_USERNAME=root
Y2W_DB_PASSWORD=your_db_password
Y2W_DB_DATABASE=y2w

# 存储
Y2W_STORAGE_BASE_PATH=/path/to/data

# ASR
Y2W_ASR_APP_ID=your_volc_app_id
Y2W_ASR_ACCESS_TOKEN=your_volc_access_token

# LLM
Y2W_LLM_DEEPSEEK_API_BASE=https://api.deepseek.com/v1
Y2W_LLM_DEEPSEEK_API_KEY=your_deepseek_api_key

# FFmpeg
Y2W_FFMPEG_PATH=ffmpeg

# 视频提取（可选）
Y2W_VIDEO_COOKIE_FILE=

# 服务端口（v1.0.3.1 新增）
Y2W_SERVER_PORT=3000          # 生产 = 3000，开发 = 8001

# 日志（v1.0.3.1 新增）
Y2W_LOG_DIR=D:/d-work/data/logs/y2w
Y2W_LOG_LEVEL=INFO
```

### 11.3 启动命令

```bash
# 开发后端（端口 8001，--reload）
.\dev-backend.ps1

# 开发前端（端口 3001，vite HMR）
.\dev-frontend.ps1

# 生产部署（端口 3000，前后端同端口）
.\deploy.ps1
```

### 11.4 访问地址

| 服务 | 开发 | 生产 |
|------|------|------|
| 前端页面 | http://localhost:3001 | http://localhost:3000 |
| 后端 API | http://localhost:8001 | http://localhost:3000 |
| API 文档 | http://localhost:8001/docs | http://localhost:3000/docs |

---

## 十二、调试过程中解决的问题

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| 上传后列表不显示新任务 | 同步上传完成才创建记录 | 拆分为 init + file 两步，init 立即创建 UPLOADING 状态任务 |
| 大文件上传内存占用高 | 一次性读到内存 | 64KB chunk 流式写入磁盘 |
| XHR 进度 100% 后仍在等待 | 进度是浏览器发送量，不是服务器接收量 | 封顶 90%，onload 后跳到 100% |
| 取消上传时 XHR 仍在发送 | 前端未中止 XHR | 取消时先 `xhr.abort()` |
| 取消后错误信息被覆盖 | 处理异常覆盖了 FAILED 状态 | 6 处关键步骤前 db.refresh + 状态检测 |
| 操作列水平滚动时列头文字穿透 | fixed 列单元格背景透明 | 全局 CSS 给冻结列头加实色背景 `#272727` |
| 操作列水平滚动时抖动 | fixed-right overlay 的 transition 动画 | 禁用 transition 动画 |
| CSS 对齐属性被覆盖 | CSS `!important` 覆盖 Element Plus `align` 属性 | 改用组件属性控制对齐 |
| 开发/生产 Cookie 冲突 | Cookie 名称相同导致互相覆盖 | Cookie 名称带端口后缀 `y2w_token_{port}` |
| 开发/生产日志混写 | 同目录同文件名 | 日志文件名 `app_{port}.log` 按端口隔离 |
| status ENUM 缺少 UPLOADING 值 | `create_all()` 不自动更新已有 ENUM | `_ensure_columns_exist()` 自动 ALTER TABLE 扩展 |

---

## 十三、后续优化方向

- [ ] WebSocket 实时推送任务进度，替代前端轮询
- [ ] 支持大文件分片上传与断点续传
- [ ] 增加说话人分离（Speaker Diarization）功能
- [ ] 工具站首页导航框架，支持接入更多 AI 工具
- [ ] Docker 容器化部署
- [ ] 转写结果在线编辑与校对
- [ ] 批量上传与批量转写
- [ ] 支持更多视频网站（YouTube、抖音等）

---

*文档版本：v1.0.3.1 | 创建日期：2026-06-06 | 基于 v1.0.3 更新：新增异步上传+取消+Cookie端口隔离+双端口+日志持久化+UI修复*
