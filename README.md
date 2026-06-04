# Y2W - 音视频转文字智能工具

基于 FastAPI + Vue.js 的音视频转写工具，支持文件上传和视频网址提取两种输入方式，通过 ASR 语音识别和 LLM 大模型处理，自动生成可阅读、可导出的文字结果。

## 功能特性

- **文件上传**：拖拽或点击上传本地音视频文件，支持 mp4/avi/mkv/mov/mp3/wav/flac/m4a 格式
- **网址提取**：粘贴 Bilibili 视频链接，系统自动提取音视频并转写
- **ASR 语音识别**：接入火山引擎豆包录音文件识别模型2.0，固定使用单模型配置
- **LLM 文本优化**：接入 DeepSeek 大模型，自动修正标点、润色语句、智能分段
- **智能标题**：转写完成后自动生成摘要标题，帮助快速识别任务内容
- **多格式导出**：支持 TXT / SRT 字幕 / Markdown / JSON 四种格式

## 项目结构

```
agent-y2w-py/
├── backend/                # Python 后端
│   ├── app/
│   │   ├── config.py       # 配置管理（支持环境变量替换）
│   │   ├── database.py     # 数据库连接
│   │   ├── main.py         # FastAPI 入口
│   │   ├── models/         # 数据模型
│   │   ├── routers/        # API 路由
│   │   └── services/       # 业务逻辑（含视频提取服务）
│   ├── config.yaml         # 主配置文件（敏感信息用环境变量占位符）
│   ├── .env.example        # 环境变量模板
│   └── requirements.txt    # Python 依赖
├── frontend/               # Vue.js 前端
│   ├── src/
│   │   ├── views/          # 页面组件
│   │   ├── components/     # 通用组件
│   │   ├── router/         # 路由配置
│   │   └── utils/          # 工具函数
│   └── package.json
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
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### 前端

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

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
| `status` | ENUM('pending','processing','completed','failed') | 任务状态 |
| `asr_model` | VARCHAR(64) | 使用的 ASR 模型（固定值 `doubao_v2`） |
| `error_message` | TEXT | 错误信息 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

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

## API 文档

启动后端后访问：
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
