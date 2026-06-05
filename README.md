# Y2W - 音视频转文字智能工具


> **在线试用**：[http://ai-y2x.com](http://8.154.36.10/)

基于 FastAPI + Vue.js 的音视频转写工具，支持文件上传和视频网址提取两种输入方式，通过 ASR 语音识别和 LLM 大模型处理，自动生成可阅读、可导出的文字结果。

## 功能特性

- **文件上传**：拖拽或点击上传本地音视频文件，支持 mp4/avi/mkv/mov/mp3/wav/flac/m4a 格式
- **网址提取**：粘贴 Bilibili 视频链接，系统自动提取音视频并转写
- **ASR 语音识别**：接入火山引擎豆包录音文件识别模型2.0，固定使用单模型配置
- **LLM 文本优化**：接入 DeepSeek 大模型，自动修正标点、润色语句、智能分段
- **智能标题**：转写完成后自动生成摘要标题，帮助快速识别任务内容
- **多格式导出**：支持 TXT / SRT 字幕 / Markdown / JSON 四种格式
- **账号体系**：游客自动登录、账号注册/登录、Cookie Token 认证、用户权限隔离
- **用户管理**：管理员/TOP 用户管理面板，支持禁用/启用、管理员授权
- **一键复制**：转写结果支持一键复制，微信号点击即复制

## 项目结构

```
agent-y2w-py/
├── backend/                # Python 后端
│   ├── app/
│   │   ├── config.py       # 配置管理（支持环境变量替换 + 日志端口隔离）
│   │   ├── database.py     # 数据库连接、自动迁移、TOP账号初始化
│   │   ├── main.py         # FastAPI 入口（含生产模式静态文件挂载 + SPA fallback）
│   │   ├── models/
│   │   │   ├── task.py      # 转写任务模型
│   │   │   └── user.py      # 用户模型（SysUser, SysUserSession）
│   │   ├── routers/
│   │   │   ├── task_router.py    # 转写任务 API
│   │   │   ├── auth_router.py   # 认证 API（登录/注册/验证码/退出）
│   │   │   └── user_router.py    # 用户管理 API（转正/改密码/管理）
│   │   └── services/
│   │       ├── task_service.py   # 核心业务流程编排
│   │       ├── auth_service.py   # 认证业务逻辑
│   │       ├── auth_utils.py     # bcrypt 密码哈希
│   │       ├── captcha_service.py # 算术验证码
│   │       ├── audio_service.py  # FFmpeg 音频提取
│   │       ├── asr_service.py    # 火山引擎 ASR
│   │       └── llm_service.py    # DeepSeek 文本优化
│   ├── config.yaml         # 主配置文件（server.port 通过 Y2W_SERVER_PORT 环境变量配置）
│   ├── .env.example        # 环境变量模板
│   └── requirements.txt    # Python 依赖
├── frontend/               # Vue.js 前端
│   ├── src/
│   │   ├── views/
│   │   │   ├── HomeView.vue       # 首页：上传 + 任务列表
│   │   │   ├── TaskDetailView.vue # 详情页：结果展示 + 导出
│   │   │   ├── LoginView.vue      # 登录/注册页
│   │   │   └── ProfileView.vue    # 个人主页 + 用户管理
│   │   ├── components/     # 通用组件
│   │   ├── router/         # 路由配置（含登录守卫）
│   │   └── utils/
│   │       ├── api.js       # Axios 封装（代理 /api，401 事件分发）
│   │       └── auth.js      # 全局认证状态管理
│   └── package.json
├── deploy.ps1              # 一键部署脚本（生产：前后端同端口 3000）
├── dev-backend.ps1         # 开发后端启动脚本（端口 8001，前台运行）
├── dev-frontend.ps1        # 开发前端启动脚本（端口 3001，前台运行）
├── owner_doc/              # 项目文档
└── .gitignore
```

## 快速开始

### 1. 环境要求

- Python 3.10+
- Node.js 18+
- MySQL 8.0+
- FFmpeg（音视频处理）

### 2. 配置环境变量

后端的敏感配置通过环境变量管理，所有敏感信息存储在 `.env` 文件中，**该文件已被 `.gitignore` 忽略，不会提交到代码仓库**。

```bash
# 进入后端目录
cd backend

# 复制环境变量模板
copy .env.example .env        # Windows
# cp .env.example .env        # macOS / Linux

# 编辑 .env 文件，填入你的实际配置值
```

#### 环境变量说明

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `Y2W_DB_HOST` | MySQL 主机地址 | `127.0.0.1` |
| `Y2W_DB_PORT` | MySQL 端口 | `3306` |
| `Y2W_DB_USERNAME` | MySQL 用户名 | `root` |
| `Y2W_DB_PASSWORD` | MySQL 密码 | `your_password` |
| `Y2W_DB_DATABASE` | 数据库名 | `y2w` |
| `Y2W_STORAGE_BASE_PATH` | 文件存储根目录 | `D:\data` (Windows) 或 `/data` (Linux) |
| `Y2W_ASR_APP_ID` | 火山引擎 APP ID | `your_app_id` |
| `Y2W_ASR_ACCESS_TOKEN` | 火山引擎 Access Token | `your_token` |
| `Y2W_LLM_DEEPSEEK_API_BASE` | DeepSeek API 地址 | `https://api.deepseek.com/v1` |
| `Y2W_LLM_DEEPSEEK_API_KEY` | DeepSeek API Key | `sk-xxx` |
| `Y2W_FFMPEG_PATH` | FFmpeg 可执行文件路径 | `ffmpeg` 或完整路径 |
| `Y2W_VIDEO_COOKIE_FILE` | 视频提取 cookies.txt 路径（可选） | 留空则自动提取 Chrome cookies |
| `Y2W_SERVER_PORT` | 后端服务端口 | `3000`（生产） / `8001`（开发） |
| `Y2W_LOG_DIR` | 日志文件存放目录 | `D:/d-work/data/logs/y2w` |
| `Y2W_LOG_LEVEL` | 日志级别 | `INFO`（可选: DEBUG/WARNING/ERROR/CRITICAL） |

> **优先级**：系统环境变量 > `.env` 文件 > `config.yaml` 默认值
>
> 你也可以直接设置系统环境变量来覆盖 `.env` 文件中的值，无需修改任何代码。

### 3. 安装依赖与启动

#### 后端

```bash
cd backend

# 创建虚拟环境（推荐）
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # macOS / Linux

# 安装依赖
pip install -r requirements.txt

# 启动服务
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

#### 前端

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

## 双端口部署

项目支持**开发/生产双端口隔离**，内网穿透始终指向生产端口，开发环境独立运行互不影响。

### 端口分配

| 环境 | 访问地址 | 说明 | 日志文件 |
|------|---------|------|----------|
| 生产 | `http://localhost:3000` | 前后端同端口（FastAPI 统一服务静态文件 + API） | `app_3000.log` |
| 开发 | 后端 `http://localhost:8001`，前端 `http://localhost:3001` | 前端 vite HMR，后端 --reload | `app_8001.log` |

### 端口控制机制

双端口模式的核心是**一个环境变量控制三个维度**，`Y2W_SERVER_PORT` 同时决定：

1. **后端监听端口** — uvicorn 启动时读取此环境变量（`dev-backend.ps1` 设置为 `8001`，`deploy.ps1` 设置为 `3000`）
2. **日志文件名** — `LoggingConfig.log_path` 属性调用 `_get_server_port()` 读取同一环境变量，生成 `app_{port}.log`
3. **前端代理目标** — vite 开发服务器通过 `VITE_API_PORT` 环境变量指定后端代理目标端口（`dev-frontend.ps1` 设置为 `8001`）

```
Y2W_SERVER_PORT=8001  →  后端监听 8001 + 日志 app_8001.log
VITE_API_PORT=8001    →  前端 /api 代理 → http://localhost:8001
VITE_DEV_PORT=3001    →  前端开发服务监听 3001
```

> 生产环境无需 `VITE_API_PORT` / `VITE_DEV_PORT`，因为前后端同端口运行。

### 生产环境：前后端同端口原理

生产环境**无需单独的前端服务**，FastAPI 后端同时服务前端静态文件和 API，单一端口即可完成所有功能：

1. `/api/*` 路径 → 匹配业务路由（认证/任务/用户管理）
2. `/assets/*` 路径 → 返回 Vite 构建资源（JS/CSS/图片）
3. 其他路径 → SPA fallback，返回 `index.html`（Vue Router 在前端处理路由）

**自动检测机制**：`main.py` 启动时检查 `frontend/dist/` 目录是否存在且非空：
- 存在 → 挂载 `StaticFiles` + 注册 SPA fallback 路由，进入生产模式
- 不存在 → 跳过挂载，进入开发模式（前端由 vite dev server 提供）

> 前端构建产物存放在 `frontend/dist/`，后端启动时自动检测该目录并挂载，开发时由 vite dev server 提供服务。

### 一键部署（生产环境）

```powershell
# 在项目根目录执行
.\deploy.ps1
```

脚本执行流程：停止旧服务 → 构建前端 → 启动后端（含前端静态） → 健康检查 → 失败自动回滚

### 开发环境启动

开发环境需要分别启动后端和前端（各占一个终端窗口）：

```powershell
# 终端 1：启动后端（端口 8001，--reload）
.\dev-backend.ps1

# 终端 2：启动前端（端口 3001，vite HMR）
.\dev-frontend.ps1
```

开发环境特性：后端带 `--reload`（代码改动自动生效）、前端 vite HMR（Vue 组件瞬间更新）、API 代理指向开发端口 `8001`、日志写入独立文件 `app_8001.log`

> **核心思路**：内网穿透始终指向 `3000`（前后端同端口），开发在 `8001/3001` 上进行。确认没问题后运行 `./deploy.ps1` 一键上线。

## 日志系统

项目日志同时输出到**控制台**和**文件**，文件日志按服务端口隔离。

### 日志配置

通过 `.env` 环境变量控制：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `Y2W_LOG_DIR` | 日志文件目录 | `D:/d-work/data/logs/y2w` |
| `Y2W_LOG_LEVEL` | 日志级别 | `INFO` |

### 日志特性

- **文件持久化**：日志写入 `app_{port}.log`（如 `app_3000.log`、`app_8001.log`），按端口隔离，多实例互不干扰
- **自动滚动**：单文件超过 10MB 自动滚动（`app_3000.log` → `app_3000.log.1` ...），保留 5 个备份
- **UTF-8 编码**：日志文件使用 UTF-8 编码
- **控制台同步输出**：日志同时打印到终端，便于实时调试

### 日志持久化内核

日志系统的核心实现在 `config.py` 和 `main.py` 中，关键机制如下：

**1. 端口隔离命名**：

`LoggingConfig.log_path` 是一个动态属性，调用 `_get_server_port()` 读取 `Y2W_SERVER_PORT` 环境变量，拼接为 `app_{port}.log`。这确保了生产端口（3000）和开发端口（8001）的日志文件互不冲突，可以同时运行两个实例而不丢失日志。

```python
# config.py
class LoggingConfig(BaseModel):
    log_dir: str = "D:\d-work\data\logs\y2w"
    max_size_mb: int = 10
    backup_count: int = 5

    @property
    def log_path(self) -> Path:
        port = _get_server_port()          # 读取 Y2W_SERVER_PORT 环境变量
        return Path(self.log_dir) / f"app_{port}.log"

def _get_server_port() -> int:
    return int(os.environ.get("Y2W_SERVER_PORT", settings.server.port))
```

**2. 双通道输出**：

`main.py` 在应用启动前配置 `logging.basicConfig()`，注册两个 Handler：

- `StreamHandler` — 控制台输出，实时可见
- `RotatingFileHandler` — 文件持久化，自动滚动

```python
# main.py
handlers = [
    logging.StreamHandler(),                        # 控制台输出
    RotatingFileHandler(                            # 文件持久化
        str(log_file),                              # app_{port}.log
        maxBytes=settings.logging.max_size_mb * 1024 * 1024,  # 10MB 滚动
        backupCount=settings.logging.backup_count,             # 5 个备份
        encoding="utf-8",
    ),
]
logging.basicConfig(level=log_level, format=log_format, handlers=handlers)
```

**3. 目录自动创建**：

`main.py` 启动时自动创建日志目录（`mkdir(parents=True, exist_ok=True)`），无需手动建目录。

**4. 滚动策略**：

使用 Python 标准库 `logging.handlers.RotatingFileHandler`：
- 当前日志文件达到 `maxBytes`（10MB）后自动重命名为 `.1`
- 旧备份依次递增（`.1` → `.2` → ...），最多保留 `backupCount`（5）个
- 超出数量的最旧备份自动删除

> 日志文件命名示例：生产环境 `app_3000.log`，开发环境 `app_8001.log`；滚动后产生 `app_3000.log.1` ~ `app_3000.log.5`。

### 4. 安装 FFmpeg

FFmpeg 是音视频处理的必要依赖。

**Windows（推荐 winget）：**
```bash
winget install Gyan.FFmpeg
```

**macOS：**
```bash
brew install ffmpeg
```

**Linux：**
```bash
sudo apt install ffmpeg      # Debian/Ubuntu
sudo yum install ffmpeg      # CentOS/RHEL
```

安装后，将 `Y2W_FFMPEG_PATH` 环境变量设置为 `ffmpeg` 可执行文件的完整路径，或将 FFmpeg 添加到系统 PATH。

### 5. 数据库初始化

项目**无需手动建库建表**，后端启动时会自动完成数据库初始化：

1. 自动检测并创建数据库（`CREATE DATABASE IF NOT EXISTS`）
2. 自动根据 ORM 模型创建所有表（`Base.metadata.create_all`）

> 只要 MySQL 服务正常运行且 `.env` 中的数据库连接配置正确，启动后端即可自动完成初始化。

#### 数据表结构

项目当前包含以下数据表：

**`transcribe_task` — 转写任务表**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (主键，自增) | 自增 ID |
| `task_id` | VARCHAR(64) (唯一) | 任务唯一标识 |
| `task_type` | ENUM('UPLOAD','URL') | 任务类型 |
| `source_url` | VARCHAR(1024) | URL 来源地址 |
| `smart_title` | VARCHAR(256) | AI 生成的智能标题 |
| `original_filename` | VARCHAR(256) | 原始文件名 |
| `file_path` | VARCHAR(512) | 原始文件存储路径 |
| `audio_path` | VARCHAR(512) | 提取的音频文件路径 |
| `result_path` | VARCHAR(512) | 转写结果文件路径 |
| `file_size` | BIGINT | 文件大小（字节） |
| `duration` | FLOAT | 音视频时长（秒） |
| `status` | ENUM('uploading','pending','processing','completed','failed') | 任务状态 |
| `asr_model` | VARCHAR(64) | 使用的 ASR 模型（固定值 `doubao_v2`） |
| `user_no` | INT | 所属用户编号（关联 sys_user） |
| `error_message` | TEXT | 错误信息 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

**`sys_user` — 用户表**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (主键，自增) | 自增 ID |
| `user_no` | INT (唯一) | 用户编号，从 10001 递增 |
| `username` | VARCHAR(64) (唯一) | 登录账号 |
| `display_name` | VARCHAR(64) | 显示姓名 |
| `password_hash` | VARCHAR(256) | bcrypt 密码哈希 |
| `user_type` | ENUM('guest','user','admin','top') | 用户类型 |
| `status` | ENUM('active','disabled') | 账号状态 |
| `last_login_at` | DATETIME | 最后登录时间 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

**`sys_user_session` — 用户会话表**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (主键，自增) | 自增 ID |
| `user_no` | INT | 关联用户编号 |
| `token` | VARCHAR(128) (唯一) | 会话 Token |
| `ip` | VARCHAR(64) | 登录 IP |
| `last_active_at` | DATETIME | 最后活跃时间 |
| `created_at` | DATETIME | 创建时间 |

## 智能标题

ASR 转写完成后，系统自动调用 DeepSeek 大模型对转写文本进行阅读总结，生成不超过 30 字的中文摘要标题，存储到 `smart_title` 字段。

- **生成时机**：ASR 转写成功之后、LLM 文本优化之前
- **失败处理**：非关键步骤，生成失败时不阻塞主流程，字段留空
- **前端展示**：任务列表优先显示智能标题，无标题时回退显示原始文件名；详情页基本信息区展示智能标题

## ASR 模型配置

项目固定使用**豆包录音文件识别模型2.0**（`volc.seedasr.auc`，0.8元/小时），不再支持多模型切换。

### 配置结构

`config.yaml` 中 ASR 相关配置已精简为扁平结构：

```yaml
asr:
  app_id: "${Y2W_ASR_APP_ID}"
  access_token: "${Y2W_ASR_ACCESS_TOKEN}"
  resource_id: "volc.seedasr.auc"
```

### 改动说明

- 移除了 `default_model` 和 `models` 映射表，ASR 配置扁平化为 `app_id` / `access_token` / `resource_id` 三个字段
- 后端 `ASRConfig` 类直接持有三个配置项，不再有模型选择逻辑
- `VolcengineASRService` 构造函数无需 `model_key` 参数，固定读取 `settings.asr`
- 任务创建时 `asr_model` 字段固定写入 `"doubao_v2"`
- 前端移除了 ASR 模型选择下拉框，用户无需也无法选择模型
- 后端移除了 `/api/tasks/config/models` 模型列表 API

## 配置机制说明

项目采用 **`config.yaml` + `.env` 环境变量** 的双层配置机制：

1. `config.yaml` 是主配置文件，定义了所有配置项的结构和默认值，格式保持不变
2. 敏感信息（密码、密钥等）在 `config.yaml` 中以 `${ENV_VAR}` 占位符表示
3. 运行时自动从 `.env` 文件或系统环境变量中读取实际值并替换占位符
4. 此设计使得 `config.yaml` 可以安全提交到代码仓库，协作人员只需配置自己的 `.env` 文件即可

## Python 依赖说明

| 包名 | 用途 |
|------|------|
| `fastapi` | Web 框架 |
| `uvicorn[standard]` | ASGI 服务器 |
| `sqlalchemy` | ORM 数据库操作 |
| `pymysql` | MySQL 数据库驱动 |
| `cryptography` | 数据库连接加密支持 |
| `python-multipart` | 文件上传处理 |
| `aiofiles` | 异步文件操作 |
| `httpx` | 异步 HTTP 客户端（调用 ASR/LLM API） |
| `pydantic` | 数据验证与配置模型 |
| `volcengine-python-sdk` | 火山引擎 SDK（ASR 识别） |
| `pyyaml` | YAML 配置文件解析 |
| `yt-dlp` | 视频网站音视频提取 |

## 账号体系

### 用户类型

| 类型 | 说明 |
|------|------|
| `guest` | 游客，首次访问自动创建，仅可操作自己的任务 |
| `user` | 正式用户，通过注册或游客转正获得，支持账号密码登录 |
| `admin` | 管理员，可管理所有用户和任务 |
| `top` | 超级管理员，仅可通过 localhost 登录，拥有全部权限 |

### 认证机制

- **Cookie Token 认证**：登录成功后设置 `y2w_token` Cookie（HttpOnly, SameSite=Lax, 30天滑动过期）
- **游客自动登录**：首次访问自动创建游客账号并设置 Cookie
- **算术验证码**：登录/注册时需验证5分钟有效的算术验证码
- **权限隔离**：普通用户仅可操作自己的任务，管理员/TOP可操作所有任务
- **单点登录**：TOP用户仅允许一个活跃会话，普通用户最多8个

### 游客转正

游客在个人主页可转为正式用户，需设置：登录账号（3-20位字母数字下划线）、显示姓名、密码（6-20位）。转正后即可通过账号密码登录。

## API 文档

启动后端后访问：
- 生产: Swagger UI `http://localhost:3000/docs`、ReDoc `http://localhost:3000/redoc`
- 开发: Swagger UI `http://localhost:8001/docs`、ReDoc `http://localhost:8001/redoc`

### 认证相关 API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | /api/auth/captcha | 获取算术验证码 |
| POST | /api/auth/guest | 游客访问（创建临时用户） |
| POST | /api/auth/login | 账号密码登录 |
| POST | /api/auth/register | 注册正式用户 |
| POST | /api/auth/logout | 退出登录 |
| GET | /api/auth/me | 获取当前用户信息 |

### 用户管理 API

| 方法 | 路径 | 说明 |
|------|------|------|
| PUT | /api/user/upgrade | 游客转正式用户 |
| PUT | /api/user/display-name | 修改显示名 |
| PUT | /api/user/password | 修改密码 |
| GET | /api/user/list | 获取用户列表（管理员/TOP） |
| PUT | /api/user/type | 设置用户类型（仅TOP） |
| PUT | /api/user/status | 禁用/启用用户（管理员/TOP） |

### 转写任务 API

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/tasks/upload/init | 初始化上传任务（第一步：创建 UPLOADING 状态任务） |
| POST | /api/tasks/upload/{task_id}/file | 上传文件内容（第二步：XHR 流式上传） |
| POST | /api/tasks/url | 创建 URL 视频提取任务 |
| GET | /api/tasks/list | 获取任务列表 |
| GET | /api/tasks/{task_id} | 获取任务详情 |
| DELETE | /api/tasks/{task_id} | 删除任务 |
| POST | /api/tasks/{task_id}/cancel | 取消上传中/等待中的任务 |

## 更新日志

### 2025-06-05 — 异步上传与任务列表 UI 升级

**后端改动：**

- 新增 `UPLOADING` 任务状态，上传流程拆分为两步（init → file upload），任务创建后立即出现在列表中
- 上传文件内容接口改为 64KB chunk 流式写入磁盘，避免大文件内存占用
- 取消接口 `/tasks/{task_id}/cancel` 支持 uploading/pending/processing 三种状态取消，不同状态记录不同取消原因
- `process_transcribe_task` 在关键步骤前加入取消检测（db.refresh 检查 FAILED 状态），异常处理保护取消状态不被覆盖
- 数据库 `status` ENUM 自动迁移，后端启动时检测并添加 `UPLOADING` 值

**前端改动：**

- 上传流程改为两步异步：init API 快速返回 task_id，文件通过 XHR 异步上传（不阻塞页面）
- XHR 进度追踪封顶 90%（浏览器发送量 ≠ 服务器接收量），`xhr.onload` 后跳到 100%
- 上传中状态显示旋转边框 + 进度弧长（conic-gradient），弧长随进度增长并旋转
- 转写中/等待中状态显示旋转边框毛玻璃标签（conic-gradient + backdrop-filter），转写中 1.2s 旋转、等待中 3s 缓慢旋转
- 所有状态标签采用紧凑尺寸（2px 6px 内边距、11px 字体、1px 光晕边框），与"已完成"同体积
- 上传中/等待中任务显示"取消"按钮，取消时同步中止 XHR 请求
- 操作列（fixed="right"）冻结列头实色背景修复，防止水平滚动时列头文字重叠穿透
- 表格对齐优化：所有列默认居中，智能标题列数据行左对齐 + 表头居中（`header-align="center"`），各列通过 `align` 属性独立控制

**修复记录：**

- 修复上传提示文案错误（"转写中" → "上传中"）
- 修复操作列水平滚动时列头文字重叠穿透（全局 CSS 给冻结列头加实色背景 `#272727`）
- 修复 CSS `!important` 优先级覆盖 Element Plus `align` 属性的问题（改用组件属性控制对齐）
- 修复操作列水平滚动时抖动（禁用 fixed-right overlay 的 transition 动画）

## 任务状态流转

```
UPLOADING → PENDING → PROCESSING → COMPLETED（正常流程）
UPLOADING → FAILED（上传失败）
UPLOADING → FAILED（用户取消上传）
PENDING   → FAILED（用户取消排队）
PROCESSING → FAILED（转写异常）
```