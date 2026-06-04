# Y2W 实现文档 - Agent v1.0.3

> Y2W（音/视频 To 文字）个人 AI 工具站，核心功能实现文档。

---

## 一、项目概述

Y2W 是一个音视频转文字工具站，用户上传音视频文件后，系统自动完成音频提取、语音识别转写、LLM 文本优化，最终输出可阅读、可导出的文字结果。

本版本（Agent v1.0.3）在 MVP 基础上新增了完整的账号体系、用户认证与权限隔离，并完成了全局黑绿主题适配与多项 UI 优化。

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
```

### 技术栈

| 层级 | 技术选型 | 版本/说明 |
|------|----------|-----------|
| 前端 | Vue 3 + Vite + Element Plus | Vite 6.x, Element Plus 2.x |
| 后端 | Python 3.14 + FastAPI | Uvicorn ASGI 服务器 |
| 语音识别 | 火山引擎 ASR | 豆包录音文件识别模型2.0（API v3） |
| 文本优化 | DeepSeek | deepseek-v4-pro |
| 音频处理 | FFmpeg 8.1.1 | 视频提取音频、格式转换 |
| 数据库 | MySQL 8.x | SQLAlchemy ORM + PyMySQL |
| 文件存储 | 本地磁盘 | 默认 `D:\d-work\data` |

---

## 三、核心工作流程

### 3.1 端到端流程

```
用户上传文件 → 文件校验 → 保存原始文件 → 创建任务记录
                                          │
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

上传接口同步返回 `task_id`，转写处理通过 `asyncio.ensure_future` 真正异步执行：

1. **POST /api/tasks/upload** — 同步处理文件上传、校验、保存，创建任务记录（status=pending），提交后台任务
2. **后台任务** — 通过 `run_transcribe_task()` 同步入口 + `asyncio.ensure_future()` 启动真正异步任务，执行音频提取 → ASR 转写 → LLM 优化 → 保存结果
3. **前端轮询** — 每 5 秒轮询任务列表/详情接口，检测到处理中的任务时自动刷新，全部完成后停止轮询

> **注意**：FastAPI `BackgroundTasks.add_task()` 传入 `async def` 函数时会被 `await` 而非真正后台执行，需通过同步包装函数 + `asyncio.ensure_future()` 实现真正的异步。

### 3.3 任务状态流转

```
pending ──► processing ──► completed
   │              │
   │              └──► failed（记录 error_message）
   └──────────────────► failed
```

---

## 四、模块详细设计

### 4.1 项目目录结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 应用入口、生命周期、CORS
│   │   ├── config.py             # 配置管理（Pydantic + YAML）
│   │   ├── database.py           # 数据库连接、会话管理、自动建库建表、列迁移、TOP账号初始化
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── task.py           # TranscribeTask 模型、TaskStatus 枚举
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
│   │       ├── llm_service.py    # DeepSeek 文本优化、摘要、分段
│   │       ├── task_service.py   # 核心业务流程编排
│   │       ├── auth_service.py   # 认证业务逻辑（游客/注册/登录/会话/转正/改密码）
│   │       ├── auth_utils.py     # bcrypt 密码哈希/验证
│   │       └── captcha_service.py # 算术验证码生成/验证
│   ├── config.yaml               # 运行时配置文件
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── main.js               # Vue 应用入口、Element Plus 注册
│   │   ├── App.vue               # 全局布局（顶部导航栏、用户菜单、401事件监听）
│   │   ├── router/index.js       # 路由配置（含登录守卫）
│   │   ├── utils/api.js          # Axios 封装（代理 /api、withCredentials、401 事件分发）
│   │   ├── utils/auth.js         # 全局认证状态管理（reactive 简易状态）
│   │   └── views/
│   │       ├── HomeView.vue      # 首页：上传 + 任务列表
│   │       ├── TaskDetailView.vue # 详情页：结果展示 + 一键复制 + 导出
│   │       ├── LoginView.vue     # 登录/注册页（独立全屏页面）
│   │       └── ProfileView.vue   # 个人主页：基本信息 + 转正 + 改密码 + 用户管理
│   ├── vite.config.js            # Vite 配置（代理 /api → :8000）
│   └── package.json
└── owner_doc/                    # 项目文档
```

### 4.2 配置管理

配置通过 `backend/config.yaml` 集中管理，使用 Pydantic 模型加载：

```yaml
server:
  host: "0.0.0.0"
  port: 8000

database:
  host: "<Y2W_DB_HOST>"
  port: 3306
  username: "root"
  password: "<Y2W_DB_PASSWORD>"
  database: "y2w"

storage:
  base_path: "<Y2W_STORAGE_BASE_PATH>"
  max_file_size_mb: 500

asr:
  default_model: "doubao_v2"
  models:
    doubao_v2:                    # 豆包录音文件识别模型2.0（0.8元/小时）
      app_id: "<Y2W_ASR_APP_ID>"
      access_token: "<Y2W_ASR_ACCESS_TOKEN>"
      resource_id: "volc.seedasr.auc"
    large_model_standard:         # 大模型标准版（2.3元/小时）
      resource_id: "volc.bigasr.auc"
    large_model_idle:             # 大模型闲时版（1.2元/小时）
      resource_id: "volc.bigasr.idle"

llm:
  default_provider: "deepseek"
  providers:
    deepseek:
      api_base: "https://api.deepseek.com/v1"
      api_key: "sk-..."
      model: "deepseek-v4-pro"
    volcengine:
      api_base: "https://ark.cn-beijing.volces.com/api/v3"
      api_key: ""
      model: ""

ffmpeg:
  path: "C:\\Users\\...\\ffmpeg.exe"   # Windows 完整路径
```

**配置生效机制**：配置在应用启动时一次性加载为全局 `settings` 对象。开发模式下 uvicorn `--reload` 会重启进程从而重新加载配置；生产模式修改配置后需手动重启服务。

### 4.3 数据库设计

应用启动时自动完成：
1. 连接 MySQL，`CREATE DATABASE IF NOT EXISTS y2w`
2. `Base.metadata.create_all()` 自动建表

**transcribe_task 表结构：**

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT (PK, 自增) | 主键 |
| task_id | VARCHAR(64) (UNIQUE) | 任务唯一标识，格式 `y2w_{uuid_hex[:16]}` |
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

### 4.4 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/upload | 上传文件并创建转写任务 |
| POST | /api/tasks/url | 通过视频网址创建转写任务 |
| GET | /api/tasks/list | 获取任务列表（分页+状态筛选+权限隔离） |
| GET | /api/tasks/{task_id} | 获取任务详情（含转写文本，权限检查） |
| GET | /api/tasks/{task_id}/download/{format} | 下载结果（txt/srt/md/json） |
| DELETE | /api/tasks/{task_id} | 删除任务及关联文件（权限检查） |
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
| GET | / | 健康检查 |

### 4.5 火山引擎 ASR 服务

使用**大模型录音文件识别 API v3**，流程为 HTTP POST 提交 + 轮询查询：

1. **提交任务**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit`
   - 本地文件通过 `audio.data` 字段传递 base64 编码的音频
   - 请求头携带 `X-Api-App-Key`、`X-Api-Access-Key`、`X-Api-Resource-Id`、`X-Api-Request-Id`
   - 提交结果通过响应头 `X-Api-Status-Code` 判断（20000000=成功）

2. **轮询结果**：POST `https://openspeech.bytedance.com/api/v3/auc/bigmodel/query`
   - 状态码：20000000=完成，20000001=处理中，20000002=排队中，20000003=静音
   - 轮询间隔 5 秒，超时 1 小时

3. **结果解析**：从 `result.text` 提取全文，从 `result.utterances` 提取逐句时间戳

### 4.6 音频处理服务

- **音频提取**：FFmpeg 将视频/音频转为 WAV 格式（pcm_s16le, 16kHz, 单声道），适合 ASR 识别
- **时长获取**：ffprobe 获取音视频时长
- **Windows 兼容**：使用 `asyncio.to_thread` 在线程池中执行同步 subprocess 调用，避免 Windows asyncio 的 `NotImplementedError`

### 4.7 LLM 文本优化服务

调用 DeepSeek Chat Completion API，对 ASR 原始文本进行后处理：

- **文本优化**：修正标点、去除重复、润色语句
- **摘要生成**：提取关键信息
- **智能分段**：按语义合理分段

> LLM 优化为非关键步骤，失败时仅记录警告，不阻塞主流程。

### 4.8 结果文件存储

每个任务完成后，在 `{storage.result_dir}/{task_id}/` 目录下生成：

| 文件 | 说明 |
|------|------|
| transcript.txt | 原始转写纯文本 |
| optimized.txt | LLM 优化后文本 |
| utterances.json | 带时间戳的逐句数据 |
| transcript.srt | SRT 字幕格式 |
| transcript.md | Markdown 格式（含原始+优化文本） |

---

## 五、前端设计

### 5.1 页面结构

| 页面 | 路由 | 功能 |
|------|------|------|
| 登录页 | `/login` | 游客访问 / 账号登录 / 注册（全屏独立页面） |
| 首页 | `/` | 文件上传 + 任务列表 |
| 详情页 | `/task/:taskId` | 任务详情 + 转写结果展示 + 一键复制 + 导出下载 |
| 个人主页 | `/profile` | 基本信息 + 转正 + 改密码 + 用户管理 |

### 5.2 首页功能

- **上传区域**：拖拽或点击上传，一键开始转写；左上角提示图标（hover 显示，点击打开推荐视频下载工具）
- **模式切换**：滑块式切换「上传文件」/「网址提取」两种输入方式
- **任务列表**：展示智能标题、类型、大小、时长、状态、错误信息、创建时间、任务ID
- **自动刷新**：存在处理中的任务时，每 5 秒自动轮询更新状态
- **操作**：查看结果、删除任务（带确认弹窗）

### 5.3 详情页功能

- **基本信息**：任务 ID、文件名、大小、时长、ASR 模型、状态、时间等
- **处理中提示**：旋转漩涡图标 + 自动刷新
- **结果展示**：三种视图切换 — 原始转写 / 优化文本 / 逐句时间轴
- **一键复制**：文本区域右上角复制按钮（hover 显示），点击即复制到剪贴板
- **导出下载**：TXT / SRT 字幕 / Markdown / JSON 四种格式

### 5.4 登录页

- 全屏居中卡片，含 y2w 品牌 Logo
- 三个 Tab：游客访问 / 登录 / 注册
- 登录/注册需验证算术验证码
- 登录成功自动跳转首页

### 5.5 个人主页

- **基本信息**：显示用户编号、账号、姓名、类型、状态、创建时间
- **游客转正**：设置登录账号、姓名、密码后转为正式用户
- **修改显示名**：修改当前用户的显示姓名
- **修改密码**：验证旧密码后设置新密码
- **用户管理**（管理员/TOP可见）：用户列表表格，支持禁用/启用、管理员授权

### 5.6 前端认证流程

- 路由守卫：未登录访问非公开页面时跳转 `/login`
- 401 事件：Axios 拦截器监听 401 响应，自动跳转登录页
- Cookie 传递：`withCredentials: true`，Vite 代理同源无跨域问题

### 5.7 全局 UI 主题

- **黑绿配色**：以 `#000` / `#1E1E1E` / `#2ADB5C` 为核心色的暗色主题
- **Element Plus 全局覆盖**：Table、MessageBox、Dialog、Dropdown、Tooltip、Pagination、Descriptions、Loading 等组件均适配黑绿主题
- **固定列背景修复**：表格 `fixed` 列单元格设置不透明背景，避免横向滚动时文字穿透
- **确认弹窗优化**：去掉图标、标题与内容一体化、无分隔线
- **页头标题**：`y` 白色 + `2w` 绿色，与登录页一致

---

## 六、部署与运行

### 6.1 环境要求

- Python 3.14+
- Node.js 18+
- MySQL 8.x（远程数据库，通过 Y2W_DB_HOST 环境变量配置）
- FFmpeg 8.1.1（已通过 winget 安装）

### 6.2 启动命令

```bash
# 后端（在 backend/ 目录下）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 前端（在 frontend/ 目录下）
npm run dev
```

### 6.3 访问地址

| 服务 | 地址 |
|------|------|
| 前端页面 | http://localhost:3000 |
| 后端 API | http://localhost:8000 |
| API 文档 | http://localhost:8000/docs |

---

# 七、账号体系

### 7.1 用户模型

| 字段 | 类型 | 说明 |
|------|------|------|
| user_no | INT (唯一) | 用户编号，从 10001 递增，永不回收 |
| username | VARCHAR(64) (唯一) | 登录账号 |
| display_name | VARCHAR(64) | 显示姓名 |
| password_hash | VARCHAR(256) | bcrypt 密码哈希 |
| user_type | ENUM('guest','user','admin','top') | 用户类型 |
| status | ENUM('active','disabled') | 账号状态 |
| last_login_at | DATETIME | 最后登录时间 |

### 7.2 会话模型

| 字段 | 类型 | 说明 |
|------|------|------|
| user_no | INT | 关联用户编号 |
| token | VARCHAR(128) (唯一) | 64 位随机 Token |
| ip | VARCHAR(64) | 登录 IP |
| last_active_at | DATETIME | 最后活跃时间（每次请求续期） |

### 7.3 认证流程

1. 首次访问 → 前端调用 `/api/auth/guest` → 创建游客用户 + 设置 Cookie
2. 登录 → 前端调用 `/api/auth/login`（含验证码） → 创建会话 + 设置 Cookie
3. 请求 → 后端通过 Cookie 中的 Token 查找会话 → 续期 last_active_at
4. 退出 → 删除会话 + 清除 Cookie

### 7.4 TOP 账号

- 首次启动时自动创建：username=`${Y2W_TOP_USERNAME}`，password=`${Y2W_TOP_PASSWORD}`（bcrypt），仅允许 localhost 登录
- 单点登录：TOP 用户新登录会踢掉旧会话
- 历史任务归属：启动时将 `user_no` 为 NULL 的任务自动归属 TOP 用户

---

## 八、调试过程中解决的问题

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| DeepSeek API 调用 404 | `api_base` 缺少 `/v1` 路径 | config.yaml 中 `api_base` 改为 `https://api.deepseek.com/v1` |
| FFmpeg 找不到文件 | winget 安装后 PATH 未在当前终端生效 | config.yaml 中配置 FFmpeg 完整绝对路径 |
| ffprobe 找不到文件 | `replace("ffmpeg","ffprobe")` 替换了目录名中的 ffmpeg | 改用 `Path.name.replace()` 仅替换文件名部分 |
| Windows asyncio 崩溃 | `create_subprocess_exec` 在 Windows 上不支持 | 使用 `asyncio.to_thread` + 同步 `subprocess.run` |
| 转写任务不异步 | `BackgroundTasks.add_task()` 传入 async 函数会被 await | 改用同步入口 `run_transcribe_task()` + `asyncio.ensure_future()` |
| 401 Unauthorized | Cookie 未设置 `path="/"` | `set_cookie` 和 `delete_cookie` 显式设置 `path="/"` |
| 表格斑马纹白色 | `td` 背景未覆盖，透出默认白色 | `td.el-table__cell` 设 `background: transparent`，斑马纹行 td 显式覆盖 |
| 固定列文字穿透 | fixed 列单元格背景透明 | 为 `.el-table-fixed-column--right/left` 设不透明背景 |
| 下拉选项白色闪烁 | 默认 focus/active 状态未覆盖 | 覆盖 `:hover/:focus/:active/.is-focus` 全状态 |

---

## 九、后续优化方向

- [ ] WebSocket 实时推送任务进度，替代前端轮询
- [ ] 支持大文件分片上传与断点续传
- [ ] 增加说话人分离（Speaker Diarization）功能
- [ ] 工具站首页导航框架，支持接入更多 AI 工具
- [ ] Docker 容器化部署
- [ ] 转写结果在线编辑与校对
- [ ] 批量上传与批量转写

---

*文档版本：v1.0.3 | 更新日期：2026-06-05*
