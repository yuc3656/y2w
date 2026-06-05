# Y2W 实现文档 - Agent v1.0.3

> Y2W（音/视频 To 文字）个人 AI 工具站，v1.0.3 在 v1.0.1（视频网址提取）基础上新增完整的账号体系、用户认证与权限隔离、智能标题生成，并完成全局黑绿主题适配与多项 UI 优化。

---

## 一、项目概述

Y2W 是一个音视频转文字工具站，支持两种输入方式：

1. **文件上传**：用户上传本地音视频文件
2. **网址提取**：用户粘贴视频网页地址（如 Bilibili），系统自动提取音视频

系统自动完成视频提取、音频处理、语音识别转写、LLM 文本优化（含智能标题生成），最终输出可阅读、可导出的文字结果。

本版本（v1.0.3）新增功能：
- **账号体系**：游客/正式用户/管理员/TOP 四级角色，Cookie 认证 + 权限隔离
- **智能标题**：LLM 自动生成任务标题，替代原始文件名展示
- **全局 UI**：黑绿主题适配、毛玻璃效果、漩涡动画图标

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

1. **POST /api/tasks/upload** — 同步处理文件上传、校验、保存，创建任务记录（status=pending），提交后台任务
2. **POST /api/tasks/url** — 校验 URL 格式和支持的网站，创建占位任务记录（status=pending），提交后台任务
3. **后台任务** — 通过 `run_transcribe_task()` 同步入口 + `asyncio.ensure_future()` 启动真正异步任务，执行视频提取（如需）→ 音频处理 → ASR 转写 → 智能标题生成 → LLM 优化 → 保存结果
4. **前端轮询** — 每 5 秒轮询任务列表/详情接口，检测到处理中的任务时自动刷新，全部完成后停止轮询

> **注意**：FastAPI `BackgroundTasks.add_task()` 传入 `async def` 函数时会被 `await` 而非真正后台执行，需通过同步包装函数 `run_transcribe_task()` + `asyncio.ensure_future()` 实现真正的异步。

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

- Bilibili（bilibili.com, b23.tv, bilibili.cn）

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

#### Cookie 缓存

- Chrome 提取的 cookies.txt 缓存 30 分钟（`_COOKIE_CACHE_TTL = 1800`）
- 缓存文件存储在系统临时目录 `%TEMP%\y2w_bilibili_cookies.txt`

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

- 新增滑块式上传/网址模式切换器
- 网址模式：URL 输入框 + 提交按钮
- 任务列表新增"类型"列（上传/网址 badge 标识）

#### 详情页（TaskDetailView.vue）

- 基本信息新增"类型"字段（badge 展示）
- 基本信息新增"来源网址"字段（超链接，长 URL 自动截断，tooltip 展示完整地址）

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

---

## 五、v1.0.3 新增功能：账号体系与智能标题

### 5.1 用户模型与角色

**SysUser 表（sys_user）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT (唯一) | 用户编号，从 10001 递增，永不回收 |
| username | VARCHAR(64) (唯一) | 登录账号 |
| display_name | VARCHAR(64) | 显示姓名 |
| password_hash | VARCHAR(256) | bcrypt 密码哈希 |
| user_type | ENUM('guest','user','admin','top') | 用户类型 |
| status | ENUM('active','disabled') | 账号状态 |
| last_login_at | DATETIME | 最后登录时间 |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

**用户类型权限矩阵：**

| 功能 | 游客(guest) | 正式(user) | 管理员(admin) | TOP |
|------|-------------|------------|---------------|-----|
| 创建任务 | ✓ | ✓ | ✓ | ✓ |
| 查看自己的任务 | ✓ | ✓ | ✓ | ✓ |
| 查看所有任务 | - | - | ✓ | ✓ |
| 删除自己的任务 | ✓ | ✓ | ✓ | ✓ |
| 删除所有任务 | - | - | ✓ | ✓ |
| 游客转正 | ✓ | - | - | - |
| 修改显示名 | - | ✓ | ✓ | ✓ |
| 修改密码 | - | ✓ | ✓ | ✓ |
| 禁用/启用用户 | - | - | ✓ | ✓ |
| 授权管理员 | - | - | - | ✓ |
| 本地登录 | - | ✓ | ✓ | ✓（仅localhost） |

### 5.2 会话模型（sys_user_session）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT | 关联用户编号 |
| token | VARCHAR(128) (唯一) | 64 位随机 Token |
| ip | VARCHAR(45) | 登录 IP |
| last_active_at | DATETIME | 最后活跃时间（每次请求续期） |
| created_at | DATETIME | 创建时间 |

**会话规则：**
- 普通用户最多 8 个并发会话
- TOP 用户单点登录（新登录踢掉旧会话）
- 会话无硬性过期时间，靠 `last_active_at` 续期

### 5.3 认证流程

```
首次访问 ──► 前端调用 /api/auth/guest ──► 创建游客用户 + 设置 Cookie
                                           │
登录 ──► 前端调用 /api/auth/login ─────► 验证码校验 → 密码校验 → 创建会话 + 设置 Cookie
                                           │
请求 ──► 后端 Cookie 中的 Token ───────► 查找会话 → 续期 last_active_at → 返回用户
                                           │
退出 ──► 前端调用 /api/auth/logout ────► 删除会话 + 清除 Cookie
```

**Cookie 参数：**
- 名称：`y2w_token`
- 值：64 位随机字符串
- 属性：`HttpOnly`、`SameSite=Lax`、`Path=/`、`Max-Age=30天`
- 退出时 `delete_cookie(key, path="/")`

### 5.4 TOP 账号

- 首次启动时自动创建：`username=${Y2W_TOP_USERNAME}`、`password=${Y2W_TOP_PASSWORD}`（bcrypt 哈希）
- 仅允许 localhost 登录（`127.0.0.1`、`::1`、`localhost`）
- 单点登录：TOP 用户新登录会踢掉旧会话
- 历史任务归属：启动时将 `user_no` 为 NULL 的任务自动归属 TOP 用户

### 5.5 算术验证码

登录/注册需验证算术验证码：

- 生成随机算术题（加/减/乘，1-20 范围）
- 服务端内存缓存答案（`_captcha_store` 字典），5 分钟过期
- 验证后立即删除（一次性使用）
- 前端通过 `/api/auth/captcha` 获取题目和 `captcha_id`

### 5.6 智能标题生成

v1.0.3 新增 LLM 自动生成任务标题功能：

- 任务处理流程中新增 Step 3：调用 `LLMTextService.generate_title()` 生成不超过 30 字的中文摘要标题
- 生成的标题写入 `smart_title` 字段，替代原始文件名在任务列表中展示
- 非关键步骤，失败时仅记录警告，不阻塞主流程
- 标题生成 prompt 要求简洁、突出核心主题、不加引号或前缀

### 5.7 新增 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | /api/auth/captcha | 获取算术验证码 |
| POST | /api/auth/guest | 游客访问（创建临时用户） |
| POST | /api/auth/login | 账号密码登录 |
| POST | /api/auth/register | 注册正式用户 |
| POST | /api/auth/logout | 退出登录 |
| GET | /api/auth/me | 获取当前用户信息 |
| PUT | /api/user/upgrade | 游客转正式用户 |
| PUT | /api/user/display-name | 修改显示名 |
| PUT | /api/user/password | 修改密码 |
| GET | /api/user/list | 获取用户列表（管理员/TOP） |
| PUT | /api/user/type | 设置用户类型（仅TOP） |
| PUT | /api/user/status | 禁用/启用用户（管理员/TOP） |

### 5.8 数据库自动迁移

新增字段通过 `_ensure_columns_exist()` 函数自动迁移：

1. 检查 `INFORMATION_SCHEMA.COLUMNS` 判断缺失列
2. 自动执行 `ALTER TABLE ADD COLUMN` 补充 `task_type`、`source_url`、`smart_title`、`user_no` 列
3. 自动修复 ENUM 大小写不一致问题（小写 'upload' → 大写 'UPLOAD'）

> SQLAlchemy Enum 使用 Python 枚举的 `.name`（大写）作为 MySQL ENUM 值，ALTER TABLE 时必须使用大写。

---

## 六、模块详细设计

### 6.1 项目目录结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 应用入口、生命周期、CORS
│   │   ├── config.py             # 配置管理（Pydantic + YAML + 环境变量）
│   │   ├── database.py           # 数据库连接、会话管理、自动建库建表、列迁移、TOP账号初始化、历史数据迁移
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── task.py           # TranscribeTask 模型、TaskStatus/TaskType 枚举
│   │   │   └── user.py           # SysUser / SysUserSession 模型、UserType / UserStatus 枚举
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   ├── task_router.py    # 转写任务 RESTful API（含用户认证+权限隔离）
│   │   │   ├── auth_router.py    # 认证 API（登录/注册/验证码/退出/当前用户）
│   │   │   └── user_router.py    # 用户管理 API（转正/改密码/改名字/管理）
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── audio_service.py  # FFmpeg 音频提取、ffprobe 时长获取
│   │       ├── asr_service.py    # 火山引擎 ASR 语音识别（API v3）
│   │       ├── llm_service.py    # DeepSeek 文本优化、摘要、分段、智能标题生成
│   │       ├── task_service.py   # 核心业务流程编排（含视频提取+智能标题步骤）
│   │       ├── auth_service.py   # 认证业务逻辑（游客/注册/登录/会话/转正/改密码）
│   │       ├── auth_utils.py     # bcrypt 密码哈希/验证
│   │       ├── captcha_service.py # 算术验证码生成/验证
│   │       └── video_extractor_service.py  # yt-dlp 视频提取 + Chrome Cookie 提取
│   ├── config.yaml               # 运行时配置文件（敏感信息用环境变量占位符）
│   ├── .env.example              # 环境变量模板
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── main.js               # Vue 应用入口、Element Plus 注册
│   │   ├── App.vue               # 全局布局（顶部导航栏、用户菜单、401事件监听）
│   │   ├── router/index.js       # 路由配置（含登录守卫）
│   │   ├── style.css             # 全局黑绿主题、Design Tokens、Element Plus 深色覆盖
│   │   ├── utils/api.js          # Axios 封装（代理 /api、withCredentials、401 事件分发）
│   │   ├── utils/auth.js         # 全局认证状态管理（reactive 简易状态）
│   │   └── views/
│   │       ├── HomeView.vue      # 首页：上传/网址 + 智能标题 + 任务列表
│   │       ├── TaskDetailView.vue # 详情页：结果展示 + 一键复制 + 导出
│   │       ├── LoginView.vue     # 登录/注册页（独立全屏页面）
│   │       └── ProfileView.vue   # 个人主页：基本信息 + 转正 + 改密码 + 用户管理
│   ├── vite.config.js            # Vite 配置（代理 /api → :8000）
│   └── package.json
└── owner_doc/                    # 项目文档
```

### 6.2 配置管理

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
  pool_size: 5
  max_overflow: 10

storage:
  base_path: "${Y2W_STORAGE_BASE_PATH}"
  max_file_size_mb: 500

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
    volcengine:
      api_base: "https://ark.cn-beijing.volces.com/api/v3"
      api_key: ""
      model: ""

ffmpeg:
  path: "${Y2W_FFMPEG_PATH}"

supported_formats:
  video: [".mp4", ".avi", ".mkv", ".mov"]
  audio: [".mp3", ".wav", ".flac", ".m4a"]

video_extractor:
  cookie_file: "${Y2W_VIDEO_COOKIE_FILE}"
```

**配置生效机制**：配置在应用启动时一次性加载为全局 `settings` 对象。加载流程：
1. 先加载 `.env` 文件到环境变量（不覆盖已存在的）
2. 读取 `config.yaml`，递归解析 `${...}` 占位符替换为环境变量值
3. 用 Pydantic `AppConfig` 模型验证并构建配置对象

开发模式下 uvicorn `--reload` 会重启进程从而重新加载配置；生产模式修改配置后需手动重启服务。

### 6.3 数据库设计

应用启动时自动完成：
1. 连接 MySQL，`CREATE DATABASE IF NOT EXISTS y2w`
2. `Base.metadata.create_all()` 自动建表
3. `_ensure_columns_exist()` 自动迁移新增列和修复 ENUM 大小写
4. `_init_top_account()` 初始化 TOP 账号
5. `_migrate_legacy_tasks()` 历史数据迁移（NULL user_no → TOP 用户）

**transcribe_task 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT | 客户编号，关联 sys_user（v1.0.3 新增） |
| task_id | VARCHAR(64) (UNIQUE) | 任务唯一标识，格式 `y2w_{uuid_hex[:16]}` |
| task_type | ENUM('UPLOAD','URL') | 任务类型（v1.0.1 新增） |
| source_url | VARCHAR(1024) | URL 来源地址（v1.0.1 新增） |
| smart_title | VARCHAR(256) | AI 生成的智能标题（v1.0.3 新增） |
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

**sys_user 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT (唯一) | 用户编号，从 10001 递增，永不回收 |
| username | VARCHAR(64) (唯一) | 登录账号 |
| display_name | VARCHAR(64) | 显示姓名 |
| password_hash | VARCHAR(256) | bcrypt 密码哈希 |
| user_type | ENUM('guest','user','admin','top') | 用户类型 |
| status | ENUM('active','disabled') | 账号状态 |
| last_login_at | DATETIME | 最后登录时间 |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

**sys_user_session 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| user_no | INT | 关联用户编号 |
| token | VARCHAR(128) (唯一) | 64 位随机 Token |
| ip | VARCHAR(45) | 登录 IP |
| last_active_at | DATETIME | 最后活跃时间（每次请求续期） |
| created_at | DATETIME | 创建时间 |

### 6.4 完整 API 接口清单

**转写任务：**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/upload | 上传文件并创建转写任务（需登录） |
| POST | /api/tasks/url | 通过视频网址创建转写任务（需登录） |
| GET | /api/tasks/list | 获取任务列表（分页+状态筛选+权限隔离） |
| GET | /api/tasks/{task_id} | 获取任务详情（含转写文本，权限检查） |
| GET | /api/tasks/{task_id}/download/{format} | 下载结果（txt/srt/md/json） |
| DELETE | /api/tasks/{task_id} | 删除任务及关联文件（权限检查） |
| GET | / | 健康检查 |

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

### 6.5 火山引擎 ASR 服务

使用**大模型录音文件识别 API v3**，流程为 HTTP POST 提交 + 轮询查询：

1. **提交任务**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit`
   - 本地文件通过 `audio.data` 字段传递 base64 编码的音频
   - 请求头携带 `X-Api-App-Key`、`X-Api-Access-Key`、`X-Api-Resource-Id`、`X-Api-Request-Id`
   - 提交结果通过响应头 `X-Api-Status-Code` 判断（20000000=成功）

2. **轮询结果**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/query`
   - 状态码：20000000=完成，20000001=处理中，20000002=排队中，20000003=静音
   - 轮询间隔 5 秒，超时 1 小时

3. **结果解析**：从 `result.text` 提取全文，从 `result.utterances` 提取逐句时间戳

> 当前配置固定使用豆包录音文件识别模型2.0（`resource_id=volc.seedasr.auc`），如需切换其他模型可修改 config.yaml 中 `asr.resource_id`。

### 6.6 音频处理服务

- **音频提取**：FFmpeg 将视频/音频转为 WAV 格式（pcm_s16le, 16kHz, 单声道），适合 ASR 识别
- **时长获取**：ffprobe 获取音视频时长
- **Windows 兼容**：使用 `asyncio.to_thread` 在线程池中执行同步 subprocess 调用，避免 Windows asyncio 的 `NotImplementedError`

### 6.7 LLM 文本优化服务

调用 DeepSeek Chat Completion API，对 ASR 原始文本进行后处理：

- **智能标题**（v1.0.3 新增）：根据转写内容生成不超过 30 字的摘要标题
- **文本优化**：修正标点、去除重复、润色语句
- **摘要生成**：提取关键信息
- **智能分段**：按语义合理分段

> 所有 LLM 功能为非关键步骤，失败时仅记录警告，不阻塞主流程。

### 6.8 结果文件存储

每个任务完成后，在 `{storage.result_dir}/{task_id}/` 目录下生成：

| 文件 | 说明 |
|------|------|
| transcript.txt | 原始转写纯文本 |
| optimized.txt | LLM 优化后文本 |
| utterances.json | 带时间戳的逐句数据 |
| transcript.srt | SRT 字幕格式 |
| transcript.md | Markdown 格式（含原始+优化文本） |

---

## 七、前端设计

### 7.1 页面结构

| 页面 | 路由 | 功能 |
|------|------|------|
| 登录页 | `/login` | 游客访问 / 账号登录 / 注册（全屏独立页面） |
| 首页 | `/` | 上传/网址 + 智能标题 + 任务列表 |
| 详情页 | `/task/:taskId` | 任务详情 + 转写结果展示 + 一键复制 + 导出下载 |
| 个人主页 | `/profile` | 基本信息 + 转正 + 改密码 + 用户管理 |

### 7.2 首页功能

- **模式切换**：滑块式切换「上传文件」/「网址提取」两种输入方式
- **上传区域**：拖拽或点击上传，一键开始转写；左上角提示图标（hover 显示，点击打开推荐视频下载工具）
- **网址输入**：粘贴视频 URL，提交提取
- **任务列表**：展示智能标题、类型、大小、时长、状态、错误信息、创建时间、任务ID
- **自动刷新**：存在处理中的任务时，每 5 秒自动轮询更新状态
- **操作**：查看结果、删除任务（带确认弹窗）

### 7.3 详情页功能

- **基本信息**：任务 ID、智能标题、文件名、类型（badge）、来源网址（截断+tooltip）、大小、时长、ASR 模型、状态、时间等
- **处理中提示**：漩涡旋转图标 + 自动刷新
- **结果展示**：三种视图切换 — 原始转写 / 优化文本 / 逐句时间轴（滑块式 Tab）
- **一键复制**：文本区域右上角复制按钮（hover 显示），点击即复制到剪贴板
- **导出下载**：TXT / SRT 字幕 / Markdown / JSON 四种格式

### 7.4 登录页

- 全屏居中卡片，含 y2w 品牌 Logo（漩涡动画图标）
- 游客访问按钮（绿色漩涡图标）
- 两个 Tab：登录 / 注册
- 登录/注册需验证算术验证码
- 登录成功自动跳转首页

### 7.5 个人主页

- **基本信息**：显示用户编号、账号、姓名、类型、状态、创建时间
- **游客转正**：设置登录账号、姓名、密码后转为正式用户
- **修改显示名**：修改当前用户的显示姓名
- **修改密码**：验证旧密码后设置新密码
- **用户管理**（管理员/TOP可见）：用户列表表格，支持禁用/启用、管理员授权

### 7.6 前端认证流程

- 路由守卫：未登录访问非公开页面时跳转 `/login`；已登录访问 `/login` 时重定向首页
- 401 事件：Axios 拦截器监听 401 响应，触发 `auth:unauthorized` 事件，App.vue 监听并跳转登录页
- Cookie 传递：`withCredentials: true`，Vite 代理同源无跨域问题
- 全局状态：`authState`（reactive 简易状态管理，无需 Pinia/Vuex）

### 7.7 全局 UI 主题

**黑绿配色 Design Tokens：**

| Token | 值 | 用途 |
|-------|------|------|
| `--y2w-bg` | `#000000` | 页面背景 |
| `--y2w-bg-elevated` | `#1A1A1A` | 提升层背景 |
| `--y2w-bg-card` | `#1E1E1E` | 卡片背景 |
| `--y2w-bg-hover` | `#282828` | 悬停背景 |
| `--y2w-bg-input` | `#242424` | 输入框背景 |
| `--y2w-green` | `#2ADB5C` | 主绿色 |
| `--y2w-green-light` | `#6AE97A` | 亮绿色 |
| `--y2w-green-deep` | `#1FAF48` | 深绿色 |
| `--y2w-green-muted` | `rgba(42,219,92,0.12)` | 柔化绿色 |
| `--y2w-text` | `#D9D9D6` | 正文文字 |
| `--y2w-text-h` | `#FFFFFF` | 高亮文字 |
| `--y2w-text-muted` | `#999999` | 柔化文字 |
| `--y2w-border` | `#333333` | 边框 |
| `--y2w-r-sm/md/lg` | `8px/12px/16px` | 圆角 |
| `--y2w-font` | Inter, system-ui | 正文字体 |
| `--y2w-font-mono` | DM Mono, Consolas | 等宽字体 |

**Element Plus 全局覆盖：**
- Card、Button、Table、MessageBox、Dialog、Dropdown、Tooltip、Pagination、Descriptions、Loading、Message、Input、Select、Upload、Tag、Timeline、Popconfirm 等组件均适配黑绿主题
- 毛玻璃效果：`backdrop-filter: blur(20px)` 用于卡片、弹窗、下拉菜单等
- 固定列背景修复：表格 `fixed` 列单元格设置不透明背景，避免横向滚动时文字穿透
- 确认弹窗优化：去掉图标、标题与内容一体化、无分隔线
- 页头标题：`y` 白色 + `2` 绿色 + `w` 白色渐变，与登录页一致

**漩涡动画图标：**
- 全局自定义 SVG 漩涡花瓣图标（4瓣交替绿色/灰色），贯穿 Logo、上传区域、开始按钮、处理中状态、Loading 遮罩、登录页等
- 旋转动画 `spinSmooth`：8s 慢速（Logo）或 2s 快速（处理/Loading）

---

## 八、部署与运行

### 8.1 环境要求

- Python 3.14+
- Node.js 18+
- MySQL 8.x（远程数据库，通过环境变量配置）
- FFmpeg（音视频处理，winget 安装后需配置完整路径）
- yt-dlp（视频提取，pip 安装）

### 8.2 启动命令

```bash
# 后端（在 backend/ 目录下）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 前端（在 frontend/ 目录下）
npm run dev
```

### 8.3 环境变量配置

复制 `backend/.env.example` 为 `backend/.env`，填写实际值：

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
```

### 8.4 访问地址

| 服务 | 地址 |
|------|------|
| 前端页面 | http://localhost:3000 |
| 后端 API | http://localhost:8000 |
| API 文档 | http://localhost:8000/docs |

### 8.5 Bilibili 视频提取的 Cookies 配置

如需提取 Bilibili 视频音频，需配置有效的 cookies：

1. **推荐方式**：安装 Chrome 扩展 "Get cookies.txt LOCALLY"，访问 bilibili.com 后导出 cookies.txt，在 `.env` 中配置 `Y2W_VIDEO_COOKIE_FILE` 路径
2. **自动提取**：Chrome 未运行时，系统自动从 Chrome 本地数据提取 cookies（仅 Windows）
3. **无 cookies**：部分视频可能因 Bilibili 反爬（HTTP 412）而提取失败

---

## 九、调试过程中解决的问题

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| DeepSeek API 调用 404 | `api_base` 缺少 `/v1` 路径 | config.yaml 中 `api_base` 改为含 `/v1` 的完整路径 |
| FFmpeg 找不到文件 | winget 安装后 PATH 未在当前终端生效 | config.yaml 中配置 FFmpeg 完整绝对路径 |
| ffprobe 路径推导错误 | `replace("ffmpeg","ffprobe")` 替换了目录名中的 ffmpeg | 改用 `Path.name.replace()` 仅替换文件名部分 |
| Windows asyncio 崩溃 | `create_subprocess_exec` 在 Windows 上不支持 | 使用 `asyncio.to_thread` + 同步 `subprocess.run` |
| 转写任务不异步 | `BackgroundTasks.add_task()` 传入 async 函数会被 await | 改用同步入口 `run_transcribe_task()` + `asyncio.ensure_future()` |
| 401 Unauthorized | Cookie 未设置 `path="/"` | `set_cookie` 和 `delete_cookie` 显式设置 `path="/"` |
| 表格斑马纹白色 | `td` 背景未覆盖，透出默认白色 | `td.el-table__cell` 设 `background: transparent`，斑马纹行 td 显式覆盖 |
| 固定列文字穿透 | fixed 列单元格背景透明 | 为 `.el-table-fixed-column--right/left` 设不透明背景 |
| 下拉选项白色闪烁 | 默认 focus/active 状态未覆盖 | 覆盖 `:hover/:focus/:active/.is-focus` 全状态 |
| 存量数据查不出来 | `create_all()` 不自动添加新列 | 新增 `_ensure_columns_exist()` 迁移函数 |
| ENUM 大小写不匹配 | ALTER TABLE 用小写，Python Enum .name 为大写 | ALTER TABLE 使用大写 ENUM 值 + 自动修复已有列 |
| Bilibili 412 反爬 | yt-dlp 未携带 cookies | 三级 Cookie 策略 + http_headers 模拟浏览器 |
| Chrome Cookies 文件锁 | Chrome 运行时锁死 Cookies 文件 | 多策略复制 + 手动导出 cookies.txt 备选方案 |
| yt-dlp 找不到 ffmpeg | 未告知 yt-dlp ffmpeg 所在目录 | 配置 `ffmpeg_location` 指向 FFmpeg 目录 |
| 前端无法查看错误信息 | 任务列表缺少错误信息列 | 在 HomeView 表格中新增"错误信息"列 |
| 历史任务无归属 | 旧版任务没有 user_no 字段 | 启动时自动将 NULL user_no 的任务归属 TOP 用户 |

---

## 十、后续优化方向

- [ ] WebSocket 实时推送任务进度，替代前端轮询
- [ ] 支持大文件分片上传与断点续传
- [ ] 增加说话人分离（Speaker Diarization）功能
- [ ] 工具站首页导航框架，支持接入更多 AI 工具
- [ ] Docker 容器化部署
- [ ] 转写结果在线编辑与校对
- [ ] 批量上传与批量转写
- [ ] 支持更多视频网站（YouTube、抖音等）
- [ ] ASR 模型多选支持（大模型标准版/闲时版）

---

*文档版本：v1.0.3 | 创建日期：2026-06-05 | 基于 v1.0.1 更新：新增账号体系+权限隔离+智能标题+全局UI主题*