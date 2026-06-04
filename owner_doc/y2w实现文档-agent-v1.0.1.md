# Y2W 实现文档 - Agent v1.0.1

> Y2W（音/视频 To 文字）个人 AI 工具站，v1.0.1 增加视频网址提取转写功能。

---

## 一、项目概述

Y2W 是一个音视频转文字工具站，支持两种输入方式：

1. **文件上传**：用户上传本地音视频文件
2. **网址提取**：用户粘贴视频网页地址（如 Bilibili），系统自动提取音视频

系统自动完成视频提取、音频处理、语音识别转写、LLM 文本优化，最终输出可阅读、可导出的文字结果。

---

## 二、系统架构

```
┌──────────────────┐       ┌──────────────────────┐       ┌───────────────────┐
│   Vue 3 前端      │ ────► │  FastAPI 后端 API      │ ────► │  火山引擎 ASR      │
│  (Vite :3000)    │ ◄──── │    (:8000)            │ ◄──── │  豆包2.0 / 大模型   │
│  Element Plus    │       │                      │       └───────────────────┘
└──────────────────┘       └──────────────────────┘
                                  │          ▲
                           ┌──────┘          │
                           ▼                 │
                    ┌─────────────┐   ┌──────────────┐
                    │   FFmpeg    │   │  DeepSeek    │
                    │  音频提取    │   │  文本优化     │
                    └─────────────┘   └──────────────┘
                           │
                 ┌─────────┴─────────┐
                 │                   │
           ┌─────┴─────┐     ┌───────┴───────┐
           │  本地存储   │     │    MySQL      │
           │ 文件持久化  │     │  元数据管理    │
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

---

## 三、核心工作流程

### 3.1 端到端流程

```
用户输入 ──┬── 上传文件 ──► 文件校验 → 保存原始文件 → 创建任务记录
           │
           └── 粘贴网址 ──► URL 校验 → 创建占位任务记录
                                          │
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

1. **POST /api/tasks/upload** — 同步处理文件上传、校验、保存，创建任务记录（status=pending），提交后台任务
2. **POST /api/tasks/url** — 校验 URL 格式和支持的网站，创建占位任务记录（status=pending），提交后台任务
3. **后台任务** — 异步执行视频提取（如需）→ 音频处理 → ASR 转写 → LLM 优化 → 保存结果，过程中更新任务状态
4. **前端轮询** — 每 5 秒轮询任务列表/详情接口，检测到处理中的任务时自动刷新，全部完成后停止轮询

### 3.3 任务状态流转

```
pending ──► processing ──► completed
   │              │
   │              └──► failed（记录 error_message）
   └──────────────────► failed
```

---

## 四、v1.0.1 新增功能：视频网址提取转写

### 4.1 功能概述

用户在首页切换到「网址提取」模式，粘贴视频网页地址（如 Bilibili），系统自动提取音视频并执行 ASR 转写，与文件上传走相同的后续处理流程。

### 4.2 数据模型扩展

**新增 TaskType 枚举：**

```python
class TaskType(str, enum.Enum):
    UPLOAD = "upload"
    URL = "url"
```

**transcribe_task 表新增字段：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `task_type` | ENUM('UPLOAD','URL') | 任务类型，默认 UPLOAD |
| `source_url` | VARCHAR(1024) | URL 来源地址（仅 URL 类型任务） |

### 4.3 视频提取服务（video_extractor_service.py）

基于 yt-dlp 实现视频提取，核心设计：

#### 支持的网站

- Bilibili（bilibili.com, b23.tv）

#### Cookie 策略（三级回退）

Bilibili 有反爬机制，未携带 cookies 会返回 HTTP 412 错误。系统采用三级 Cookie 回退策略：

| 优先级 | 方式 | 说明 |
|--------|------|------|
| 1 | 配置的 cookiefile | 推荐。用户通过浏览器扩展（如 "Get cookies.txt LOCALLY"）导出 Netscape 格式 cookies.txt，在 config.yaml 中配置路径 |
| 2 | 自动提取 Chrome cookies | Chrome 未运行时自动提取，使用 DPAPI 解密密钥 + AES-256-GCM 解密 cookie 值 |
| 3 | 无 cookie 兜底 | 部分视频可能因 412 失败，给出友好错误提示 |

#### Chrome Cookie 提取流程

1. 读取 `%LOCALAPPDATA%\Google\Chrome\User Data\Local State` 获取加密密钥
2. 使用 Windows DPAPI (`CryptUnprotectData`) 解密 Chrome 主密钥
3. 遍历所有 Profile 的 Cookies 数据库（`rglob("Cookies")`，兼容新版 `Network/Cookies` 路径）
4. 复制被锁的 Cookies 文件到临时目录（三级策略：shutil → read_bytes → Windows API CopyFileW）
5. 使用 AES-256-GCM 解密 v10/v20 格式 cookie，或 DPAPI 解密旧版格式
6. 生成 Netscape 格式 cookies.txt 供 yt-dlp 使用

> **限制**：Chrome 运行时会完全锁死 Cookies 文件（Windows 文件锁），此时自动提取失败。用户需关闭 Chrome 或手动导出 cookies.txt。

#### yt-dlp 配置

- `ffmpeg_location`：指向配置的 FFmpeg 目录，解决音视频合并和音频提取后处理
- `format`：`bestvideo+bestaudio/best`（提取视频+音频），`merge_output_format: mp4`
- `http_headers`：模拟浏览器 User-Agent 和 Referer

### 4.4 新增 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/url | 通过视频网址创建转写任务 |

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `url` | string (Query) | 是 | 视频网页地址 |
| `asr_model` | string (Query) | 否 | ASR 模型标识 |

### 4.5 前端改动

#### 首页（HomeView.vue）

- 新增上传/网址分段选择器，切换输入模式
- 网址模式：URL 输入框 + 提交按钮
- 任务列表新增"类型"列（上传/网址 badge 标识）

#### 详情页（TaskDetailView.vue）

- 基本信息新增"类型"字段（badge 展示）
- 基本信息新增"来源网址"字段（超链接，长 URL 自动截断，el-tooltip 展示完整地址）

### 4.6 配置扩展

**config.yaml 新增 video_extractor 配置段：**

```yaml
video_extractor:
  cookie_file: "${Y2W_VIDEO_COOKIE_FILE}"   # Netscape 格式 cookies.txt 路径（可选）
```

**.env 新增环境变量：**

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `Y2W_VIDEO_COOKIE_FILE` | cookies.txt 文件路径 | 留空则尝试自动提取 Chrome cookies |

### 4.7 数据库自动迁移

新增字段通过 `_ensure_columns_exist()` 函数自动迁移：

1. 检查 `INFORMATION_SCHEMA.COLUMNS` 判断缺失列
2. 自动执行 `ALTER TABLE ADD COLUMN` 补充 `task_type` 和 `source_url` 列
3. 自动修复 ENUM 大小写不一致问题（小写 'upload' → 大写 'UPLOAD'）

> SQLAlchemy Enum 使用 Python 枚举的 `.name`（大写）作为 MySQL ENUM 值，ALTER TABLE 时必须使用大写。

---

## 五、模块详细设计

### 5.1 项目目录结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 应用入口、生命周期、CORS
│   │   ├── config.py             # 配置管理（Pydantic + YAML + 环境变量）
│   │   ├── database.py           # 数据库连接、会话管理、自动建库建表、列迁移
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   └── task.py           # TranscribeTask 模型、TaskStatus/TaskType 枚举
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   └── task_router.py    # RESTful API 路由（含 /url 接口）
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── audio_service.py  # FFmpeg 音频提取、ffprobe 时长获取
│   │       ├── asr_service.py    # 火山引擎 ASR 语音识别（API v3）
│   │       ├── llm_service.py    # DeepSeek 文本优化、摘要、分段
│   │       ├── task_service.py   # 核心业务流程编排（含视频提取步骤）
│   │       └── video_extractor_service.py  # yt-dlp 视频提取 + Chrome Cookie 提取
│   ├── config.yaml               # 运行时配置文件（敏感信息用环境变量占位符）
│   ├── .env.example              # 环境变量模板
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── main.js               # Vue 应用入口、Element Plus 注册
│   │   ├── App.vue               # 全局布局（顶部导航栏）
│   │   ├── router/index.js       # 路由配置
│   │   ├── utils/api.js          # Axios 封装（代理 /api）
│   │   └── views/
│   │       ├── HomeView.vue      # 首页：上传/网址 + 任务列表
│   │       └── TaskDetailView.vue # 详情页：结果展示 + 导出
│   ├── vite.config.js            # Vite 配置（代理 /api → :8000）
│   └── package.json
└── owner_doc/                    # 项目文档
```

### 5.2 配置管理

配置通过 `backend/config.yaml` 集中管理，使用 Pydantic 模型加载：

```yaml
server:
  host: "0.0.0.0"
  port: 8000

database:
  host: "${Y2W_DB_HOST}"
  port: ${Y2W_DB_PORT}
  username: "${Y2W_DB_USERNAME}"
  password: "${Y2W_DB_PASSWORD}"
  database: "${Y2W_DB_DATABASE}"

storage:
  base_path: "${Y2W_STORAGE_BASE_PATH}"
  max_file_size_mb: 500

asr:
  default_model: "doubao_v2"
  models:
    doubao_v2:
      app_id: "${Y2W_ASR_APP_ID}"
      access_token: "${Y2W_ASR_ACCESS_TOKEN}"
      resource_id: "volc.seedasr.auc"
    large_model_standard:
      resource_id: "volc.bigasr.auc"
    large_model_idle:
      resource_id: "volc.bigasr.idle"

llm:
  default_provider: "deepseek"
  providers:
    deepseek:
      api_base: "${Y2W_LLM_DEEPSEEK_API_BASE}"
      api_key: "${Y2W_LLM_DEEPSEEK_API_KEY}"
      model: "deepseek-v4-pro"

ffmpeg:
  path: "${Y2W_FFMPEG_PATH}"

video_extractor:
  cookie_file: "${Y2W_VIDEO_COOKIE_FILE}"
```

**配置生效机制**：配置在应用启动时一次性加载为全局 `settings` 对象。开发模式下 uvicorn `--reload` 会重启进程从而重新加载配置；生产模式修改配置后需手动重启服务。

### 5.3 数据库设计

应用启动时自动完成：
1. 连接 MySQL，`CREATE DATABASE IF NOT EXISTS y2w`
2. `Base.metadata.create_all()` 自动建表
3. `_ensure_columns_exist()` 自动迁移新增列和修复 ENUM 大小写

**transcribe_task 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| task_id | VARCHAR(64) (UNIQUE) | 任务唯一标识，格式 `y2w_{uuid_hex[:16]}` |
| task_type | ENUM('UPLOAD','URL') | 任务类型（v1.0.1 新增） |
| source_url | VARCHAR(1024) | URL 来源地址（v1.0.1 新增） |
| original_filename | VARCHAR(256) | 原始文件名 |
| file_path | VARCHAR(512) | 原始文件存储路径 |
| audio_path | VARCHAR(512) | 提取的音频文件路径 |
| result_path | VARCHAR(512) | 转写结果目录路径 |
| file_size | BIGINT | 文件大小（字节） |
| duration | FLOAT | 音视频时长（秒） |
| status | ENUM | 任务状态：pending/processing/completed/failed |
| asr_model | VARCHAR(64) | 使用的 ASR 模型标识 |
| error_message | TEXT | 错误信息 |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

### 5.4 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/upload | 上传文件并创建转写任务 |
| POST | /api/tasks/url | 通过视频网址创建转写任务（v1.0.1 新增） |
| GET | /api/tasks/list | 获取任务列表（分页+状态筛选） |
| GET | /api/tasks/{task_id} | 获取任务详情（含转写文本） |
| GET | /api/tasks/{task_id}/download/{format} | 下载结果（txt/srt/md/json） |
| DELETE | /api/tasks/{task_id} | 删除任务及关联文件 |
| GET | /api/tasks/config/models | 获取可用 ASR 模型列表 |
| GET | / | 健康检查 |

### 5.5 火山引擎 ASR 服务

使用**大模型录音文件识别 API v3**，流程为 HTTP POST 提交 + 轮询查询：

1. **提交任务**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit`
   - 本地文件通过 `audio.data` 字段传递 base64 编码的音频
   - 请求头携带 `X-Api-App-Key`、`X-Api-Access-Key`、`X-Api-Resource-Id`、`X-Api-Request-Id`
   - 提交结果通过响应头 `X-Api-Status-Code` 判断（20000000=成功）

2. **轮询结果**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/query`
   - 状态码：20000000=完成，20000001=处理中，20000002=排队中，20000003=静音
   - 轮询间隔 5 秒，超时 1 小时

3. **结果解析**：从 `result.text` 提取全文，从 `result.utterances` 提取逐句时间戳

### 5.6 音频处理服务

- **音频提取**：FFmpeg 将视频/音频转为 WAV 格式（pcm_s16le, 16kHz, 单声道），适合 ASR 识别
- **时长获取**：ffprobe 获取音视频时长
- **Windows 兼容**：使用 `asyncio.to_thread` 在线程池中执行同步 subprocess 调用，避免 Windows asyncio 的 `NotImplementedError`

### 5.7 LLM 文本优化服务

调用 DeepSeek Chat Completion API，对 ASR 原始文本进行后处理：

- **文本优化**：修正标点、去除重复、润色语句
- **摘要生成**：提取关键信息
- **智能分段**：按语义合理分段

> LLM 优化为非关键步骤，失败时仅记录警告，不阻塞主流程。

### 5.8 结果文件存储

每个任务完成后，在 `{storage.result_dir}/{task_id}/` 目录下生成：

| 文件 | 说明 |
|------|------|
| transcript.txt | 原始转写纯文本 |
| optimized.txt | LLM 优化后文本 |
| utterances.json | 带时间戳的逐句数据 |
| transcript.srt | SRT 字幕格式 |
| transcript.md | Markdown 格式（含原始+优化文本） |

---

## 六、前端设计

### 6.1 页面结构

| 页面 | 路由 | 功能 |
|------|------|------|
| 首页 | `/` | 文件上传 / 网址提取 + ASR 模型选择 + 任务列表 |
| 详情页 | `/task/:taskId` | 任务详情 + 转写结果展示 + 导出下载 |

### 6.2 首页功能

- **模式切换**：上传 / 网址提取分段选择器（v1.0.1 新增）
- **上传区域**：拖拽或点击上传，支持选择 ASR 模型，一键开始转写
- **网址输入**：粘贴视频 URL，选择 ASR 模型，提交提取（v1.0.1 新增）
- **任务列表**：展示任务 ID、文件名、类型、大小、时长、状态、错误信息、创建时间
- **自动刷新**：存在处理中的任务时，每 5 秒自动轮询更新状态
- **操作**：查看结果、删除任务（带确认弹窗）

### 6.3 详情页功能

- **基本信息**：任务 ID、文件名、类型（badge）、来源网址（截断+tooltip）、大小、时长、ASR 模型、状态、时间等
- **处理中提示**：旋转图标 + 自动刷新
- **结果展示**：三种视图切换 — 原始转写 / 优化文本 / 逐句时间轴
- **导出下载**：TXT / SRT 字幕 / Markdown / JSON 四种格式

### 6.4 前端代理配置

Vite 开发服务器将 `/api` 请求代理到后端 `http://localhost:8000`，无需跨域处理。

---

## 七、部署与运行

### 7.1 环境要求

- Python 3.10+
- Node.js 18+
- MySQL 8.x（远程数据库，通过 Y2W_DB_HOST 环境变量配置）
- FFmpeg（音视频处理，winget 安装后需配置完整路径）

### 7.2 启动命令

```bash
# 后端（在 backend/ 目录下）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 前端（在 frontend/ 目录下）
npm run dev
```

### 7.3 访问地址

| 服务 | 地址 |
|------|------|
| 前端页面 | http://localhost:3000 |
| 后端 API | http://localhost:8000 |
| API 文档 | http://localhost:8000/docs |

### 7.4 Bilibili 视频提取的 Cookies 配置

如需提取 Bilibili 视频音频，需配置有效的 cookies：

1. **推荐方式**：安装 Chrome 扩展 "Get cookies.txt LOCALLY"，访问 bilibili.com 后导出 cookies.txt，在 config.yaml 中配置 `video_extractor.cookie_file` 路径
2. **自动提取**：Chrome 未运行时，系统自动从 Chrome 本地数据提取 cookies（仅 Windows）
3. **无 cookies**：部分视频可能因 Bilibili 反爬（HTTP 412）而提取失败

---

## 八、调试过程中解决的问题

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| DeepSeek API 调用 404 | `api_base` 缺少 `/v1` 路径 | config.yaml 中 `api_base` 改为含 `/v1` 的完整路径 |
| FFmpeg 找不到文件 | winget 安装后 PATH 未在当前终端生效 | config.yaml 中配置 FFmpeg 完整绝对路径 |
| ffprobe 路径推导错误 | `replace("ffmpeg","ffprobe")` 替换了目录名中的 ffmpeg | 改用 `Path.name.replace()` 仅替换文件名部分 |
| Windows asyncio 崩溃 | `create_subprocess_exec` 在 Windows 上不支持 | 使用 `asyncio.to_thread` + 同步 `subprocess.run` |
| 前端无法查看错误信息 | 任务列表缺少错误信息列 | 在 HomeView 表格中新增"错误信息"列 |
| 存量数据查不出来 | `create_all()` 不自动添加新列 | 新增 `_ensure_columns_exist()` 迁移函数 |
| ENUM 大小写不匹配 | ALTER TABLE 用小写，Python Enum .name 为大写 | ALTER TABLE 使用大写 ENUM 值 + 自动修复已有列 |
| Bilibili 412 反爬 | yt-dlp 未携带 cookies | 三级 Cookie 策略 + http_headers 模拟浏览器 |
| Chrome Cookies 文件锁 | Chrome 运行时锁死 Cookies 文件 | 多策略复制 + 手动导出 cookies.txt 备选方案 |
| yt-dlp 找不到 ffmpeg | 未告知 yt-dlp ffmpeg 所在目录 | 配置 `ffmpeg_location` 指向 FFmpeg 目录 |

---

## 九、后续优化方向

- [ ] WebSocket 实时推送任务进度，替代前端轮询
- [ ] 支持大文件分片上传与断点续传
- [ ] 增加说话人分离（Speaker Diarization）功能
- [ ] 工具站首页导航框架，支持接入更多 AI 工具
- [ ] Docker 容器化部署
- [ ] 转写结果在线编辑与校对
- [ ] 批量上传与批量转写
- [ ] 支持更多视频网站（YouTube、抖音等）

---

*文档版本：v1.0.1 | 创建日期：2026-06-04 | 基于 v1.0 更新：新增视频网址提取转写功能*
