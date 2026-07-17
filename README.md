# Y2W — 音视频转文字智能工具

> 基于 FastAPI + Vue 3 构建的端到端语音转写平台，支持文件上传与视频网址提取两种输入方式，通过火山引擎 ASR 语音识别与 DeepSeek 大模型后处理，自动生成结构化文字结果。

在线试用1：[https://www.ai-y2w.com/landing.html](https://www.ai-y2w.com/landing.html)
在线试用2：[域名ICP备案中](https://8.154.36.10/)

## 功能特性

- **双模输入**：支持本地音视频文件上传（mp4/avi/mkv/mov/mp3/wav/flac/m4a）及 Bilibili 视频链接提取（智能音频下载，支持分享文案自动解析）
- **OSS 直传**：文件通过浏览器直传阿里云 OSS，绕过 VPS 带宽瓶颈（可选，关闭则回退传统上传）
- **异步上传**：两阶段上传（即时创建任务 + 后台流式写入），XHR 进度追踪，上传中可取消
- **ASR 语音识别**：火山引擎豆包录音文件识别模型 2.0，支持 base64 本地文件提交，连接失败自动重试（3 次指数退避）
- **长音频分段处理**：超过 50 分钟音频自动 FFmpeg 切段（50min/段），逐段送 ASR 后按时间戳偏移拼回，支持最长 5 小时
- **LLM 文本优化**：DeepSeek 大模型自动修正标点、润色语句、智能分段，非关键路径失败不阻塞
- **智能标题**：转写完成后自动生成不超过 30 字的中文摘要标题
- **原生标题**：任务列表新增"原生标题"列，上传文件显示原文件名，B 站链接显示视频真实标题
- **多格式导出**：原始转写 / 优化文本 / SRT 字幕 / JSON 四种格式，支持一键下载
- **账号体系**：游客自动登录、账号密码登录、手机号验证码登录、Cookie Token 认证（HttpOnly + SameSite=Lax + 30天有效期）
- **四级角色**：游客 / 正式用户 / 管理员 / TOP（超级管理员），权限逐级隔离
- **游客限制**：游客每日仅可转写 1 次，单次最大时长 10 分钟（可配置），超限提示转正；失败任务不计入配额
- **游客转正**：页面右上角「游客转正」按钮直达个人主页，填写账号密码并绑定手机号即可升级为正式用户
- **手机号认证**：未绑定手机号的正式用户自动降级为游客权益（1小时/月），个人主页支持绑定/解绑
- **月度配额**：所有用户每月免费时长上限（正式用户 5 小时/月，游客 1 小时/月），每月 1 日自动刷新；TOP 用户无限制
- **速率限制**：单用户每分钟 3 次、每小时 30 次、每天 60 次任务提交上限（可通过环境变量配置）
- **滑块验证码**：阿里云验证码 2.0 V3（滑块/点选图片），登录/注册/获取短信/重置密码/游客访问均需人机验证，有效防止脚本攻击。SDK 动态加载，验证通过后自动关闭弹窗
- **短信验证码**：基于阿里云号码认证服务（个人开发者可用，无需企业资质），注册/转正/绑定手机号/忘记密码均需短信验证
- **错误信息脱敏**：未预期的系统异常统一返回"处理异常，请稍后重试"，完整堆栈仅记录日志，防止敏感信息泄露
- **异常行为监控**：高频任务检测 + 邮件告警（可配置 SMTP），30 分钟内同类异常不重复通知
- **任务取消**：支持 uploading / pending / processing 三种状态的即时取消，后台任务检测 FAILED 后自动停止
- **一键复制**：转写结果支持一键复制到剪贴板
- **管理员监控**：管理员可在任务列表查看每条任务归属用户，悬浮显示用户号
- **大文件支持**：上传文件上限 5GB，长音频自动分段识别

## 系统架构

```
                             ┌───────────────────────┐
                             │    火山引擎 ASR        │
                             │  豆包录音文件识别 2.0   │
                             └───────────┬───────────┘
                                         ▲
┌──────────────────┐       ┌─────────────┴─────────┐       ┌───────────────────┐
│   Vue 3 前端      │ ────► │   FastAPI 后端         │ ────► │   DeepSeek        │
│  Vite + Element   │ ◄──── │   Python 3.14          │ ◄──── │   文本优化+标题     │
│  (开发 :3001)     │       │   (开发 :8001 / 生产:3000)│     └───────────────────┘
└────────┬─────────┘       └───────────┬─────────────┘
         │                             │
         │ OSS 直传                     │ 内网下载
         ▼                             ▼
┌────────────────┐          ┌──────────────────────┐
│  阿里云 OSS     │          │  Windows 本地存储      │
│  对象存储       │          │  uploads/audio/results│
└────────────────┘          └──────────────────────┘
         │                             │
         └───────────┬─────────────────┘
                     │
      ┌──────────────┼──────────────┐
      │              │              │
┌─────┴─────┐  ┌─────┴─────┐  ┌────┴──────┐
│  FFmpeg   │  │  MySQL    │  │  yt-dlp   │
│  音频提取  │  │  任务/用户 │  │  视频网址  │
└───────────┘  └───────────┘  └───────────┘
```

### 技术栈

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| 前端框架 | Vue 3 + Vite 6 + Element Plus 2 | Composition API，黑绿主题 + 毛玻璃全局覆盖 |
| 后端框架 | FastAPI + Uvicorn | 异步 ASGI，自动生成 Swagger / ReDoc 文档 |
| 语音识别 | 火山引擎 ASR API v3 | 豆包录音文件识别模型 2.0，提交 + 轮询模式 |
| 文本优化 | DeepSeek Chat Completion | deepseek-v4-flash（可通过环境变量切换模型） |
| 音频处理 | FFmpeg 8.x | 视频提取音频轨道（pcm_s16le / 16kHz / 单声道） |
| 视频提取 | yt-dlp | Bilibili 纯音频下载（bestaudio），三级 Cookie 策略自动反爬 |
| 数据库 | MySQL 8.x + SQLAlchemy ORM | 自动建库建表、增量列迁移、ENUM 自动扩展 |
| 认证 | bcrypt + HttpOnly Cookie | 64位随机 Token，端口隔离 Cookie 名称 |
| 文件存储 | 本地磁盘 + 阿里云 OSS | 用户直传 OSS 绕过带宽瓶颈，后端下载到本地处理，按日期分层 |

## 项目结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口：生命周期、CORS、日志配置、静态文件挂载
│   │   ├── config.py             # 配置管理：Pydantic 模型 + YAML + ${ENV} 占位符解析
│   │   ├── database.py           # 数据库：自动建库建表、列迁移、TOP 账号初始化
│   │   ├── exceptions.py             # 自定义业务异常 BusinessException
│   │   ├── models/
│   │   │   ├── task.py                # TranscribeTask 模型（含 UPLOADING 状态）
│   │   │   ├── user.py                # SysUser / SysUserSession 模型
│   │   │   ├── quota.py               # UserQuota 月度配额模型
│   │   │   ├── sms_code.py            # SmsCode 短信验证码模型
│   │   │   └── anomaly_log.py         # AnomalyLog 异常行为日志模型
│   │   ├── routers/
│   │   │   ├── task_router.py         # 任务 API：init、upload、cancel、url、list、detail、download、delete
│   │   │   ├── auth_router.py         # 认证 API：captcha、guest、login、register、logout、me、sms/send、reset-password
│   │   │   └── user_router.py         # 用户管理 API：upgrade、display-name、password、list、type、status、phone/bind、quota、quota/reset
│   │   └── services/
│   │       ├── task_service.py        # 核心转写流程编排（含取消检测、两步上传、配额消耗）
│   │       ├── audio_service.py       # FFmpeg 音频提取 + ffprobe 时长获取
│   │       ├── asr_service.py         # 火山引擎 ASR（base64 提交 + 5s 轮询）
│   │       ├── llm_service.py         # DeepSeek 文本优化、摘要、标题生成
│   │       ├── auth_service.py        # 认证逻辑（游客/注册/登录/会话管理）
│   │       ├── auth_utils.py          # bcrypt 密码哈希
│   │       ├── captcha_service.py     # 阿里云验证码 2.0 服务端校验
│   │       ├── sms_service.py         # 阿里云号码认证·短信验证码
│   │       ├── quota_service.py       # 月度配额管理（获取/检查/扣减）
│   │       ├── rate_limit_service.py  # 用户提交速率限制
│   │       ├── anomaly_service.py     # 异常行为检测与告警
│   │       ├── email_service.py       # SMTP 邮件告警
│   │       ├── oss_service.py         # 阿里云 OSS 直传：签名 URL 生成、文件下载/删除
│   │       └── video_extractor_service.py  # yt-dlp 提取 + Chrome Cookie 三级策略
│   ├── config.yaml               # 主配置文件（敏感值通过 ${...} 引用环境变量）
│   ├── .env.example              # 环境变量模板
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.vue               # 全局布局（导航栏、用户菜单、401 监听）
│   │   ├── router/index.js       # 路由配置（含登录守卫）
│   │   ├── style.css             # 全局主题：黑绿 Design Tokens + Element Plus 深度覆盖
│   │   ├── utils/
│   │   │   ├── api.js            # Axios 封装（withCredentials、401 事件分发）
│   │   │   ├── auth.js           # 全局认证状态（reactive 简易状态管理）
│   │   │   └── captcha.js        # 阿里云验证码 2.0 滑块工具
│   │   └── views/
│   │       ├── HomeView.vue      # 首页：两步上传 + XHR 进度 + 网址提取 + 任务列表
│   │       ├── TaskDetailView.vue    # 详情页：结果展示 + 三视图切换 + 一键复制 + 导出
│   │       ├── LoginView.vue     # 登录/注册页（全屏独立页面）
│   │       └── ProfileView.vue   # 个人主页：转正、改密、用户管理
│   └── package.json
├── deploy.ps1                    # 生产部署（前端构建 → 后端启动 → 健康检查）
├── dev-backend.ps1               # 开发后端启动（端口 8001，--reload）
├── dev-frontend.ps1              # 开发前端启动（端口 3001，vite HMR）
└── owner_doc/                    # 项目文档与实现记录
```

## 核心流程

### 任务状态机

```
UPLOADING ──► PENDING ──► PROCESSING ──► COMPLETED
    │              │             │
    └──────────────┼─────────────┘
                   ▼
                FAILED
```

### 端到端处理链路

```
用户输入
  │
  ├── 文件上传 ──► init API → UPLOADING
  │                   │
  │                   ├── OSS 模式：浏览器 PUT 直传 OSS → finalize-oss API → PENDING
  │                   └── 传统模式：XHR POST 流式上传 → finalize → PENDING
  │
  └── 粘贴网址 ──► URL 校验 → 创建 PENDING 任务 + 提交后台
                                            │
                                            ▼
                              ┌── OSS 直传任务：从 OSS 下载文件 → 删除 OSS 文件
        预处理？───────────────┤
                              ├── UPLOAD 类型：直接使用本地文件
                              └── URL 类型：yt-dlp 提取视频（携带 Cookie 反爬）
                                            │
                                            ▼
                              ┌── 视频文件：FFmpeg 提取音频（pcm_s16le / 16kHz / 单声道）
        文件类型？───────────────┤
                              └── 音频文件：非 WAV 格式则 FFmpeg 转码，WAV 直接使用
                                            │
                                            ▼
                                   ffprobe 获取时长
                                            │
                                            ▼
                                音频时长判断：
                                ≤50min → 单文件 ASR 提交 + 轮询
                                >50min → FFmpeg 切段 → 逐段 ASR → 合并时间戳
                                          （base64 本地提交，5s 间隔，1h 超时）
                                            │
                                            ▼
                                DeepSeek 智能标题生成（非关键步骤）
                                            │
                                            ▼
                                DeepSeek 文本优化（非关键步骤）
                                            │
                                            ▼
                                保存结果文件（txt/srt/md/json/optimized）
                                            │
                                            ▼
                                      COMPLETED
```

> **异步机制**：上传/网址提交接口同步返回 `task_id`，转写处理通过 `BackgroundTasks` + `asyncio.ensure_future()` 在后台异步执行。前端每 5 秒静默轮询进行中任务（行级 `row-key` + 原地 diff 更新，无整体刷新和 loading 闪烁），完成后自动停止。关键步骤前均有取消检测（`db.refresh` + FAILED 状态判断），确保用户取消能即时响应。

## 快速开始

### 环境要求

| 依赖 | 版本 | 用途 |
|------|------|------|
| Python | 3.10+ | 后端运行时 |
| Node.js | 18+ | 前端构建 |
| MySQL | 8.0+ | 数据持久化 |
| FFmpeg | 任意 | 音频提取与转码 |

### 1. 配置环境变量

```bash
cd backend
cp .env.example .env   # 编辑 .env 填入实际配置
```

### 2. 安装依赖

**后端：**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate  # macOS / Linux
pip install -r requirements.txt
```

**前端：**

```bash
cd frontend
npm install
```

### 3. 启动服务

```powershell
# 开发环境（两个终端分别启动，支持热重载）
.\dev-backend.ps1       # 后端 localhost:8001
.\dev-frontend.ps1      # 前端 localhost:3001

# 生产环境（前后端同端口，一键部署）
.\deploy.ps1            # 构建前端 → 启动完整服务 localhost:3000
```

### 4. 访问

| 环境 | 前端 | API 文档 |
|------|------|----------|
| 开发 | http://localhost:3001 | http://localhost:8001/docs |
| 生产 | http://localhost:3000 | http://localhost:3000/docs |

## 配置说明

项目采用 **config.yaml + .env** 双层配置机制：`config.yaml` 定义配置结构与默认值，敏感信息以 `${ENV_VAR}` 占位符形式引用环境变量，运行时自动从 `.env` 或系统环境变量中解析。

> 优先级：系统环境变量 > `.env` 文件 > `config.yaml` 默认值

### 环境变量一览

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `Y2W_SERVER_PORT` | 服务端口（同时控制日志文件名） | `3000`（生产）/ `8001`（开发） |
| `Y2W_DB_HOST` | MySQL 主机地址 | `127.0.0.1` |
| `Y2W_DB_PORT` | MySQL 端口 | `3306` |
| `Y2W_DB_USERNAME` | MySQL 用户名 | `root` |
| `Y2W_DB_PASSWORD` | MySQL 密码 | `your_password` |
| `Y2W_DB_DATABASE` | 数据库名 | `y2w` |
| `Y2W_STORAGE_BASE_PATH` | 文件存储根目录 | `/data`（Linux）或 `D:\data`（Windows） |
| `Y2W_ASR_APP_ID` | 火山引擎 APP ID | `your_app_id` |
| `Y2W_ASR_ACCESS_TOKEN` | 火山引擎 Access Token | `your_token` |
| `Y2W_LLM_DEEPSEEK_API_BASE` | DeepSeek API 地址 | `https://api.deepseek.com/v1` |
| `Y2W_LLM_DEEPSEEK_API_KEY` | DeepSeek API Key | `sk-xxx` |
| `Y2W_LLM_DEEPSEEK_MODEL` | DeepSeek 模型名称 | `deepseek-v4-flash` |
| `Y2W_FFMPEG_PATH` | FFmpeg 可执行文件路径 | `ffmpeg` 或绝对路径 |
| `Y2W_VIDEO_COOKIE_FILE` | Bilibili cookies.txt 路径（可选） | 留空则自动提取 Chrome cookies |
| `Y2W_LOG_DIR` | 日志文件目录 | `D:/d-work/data/logs/y2w` |
| `Y2W_LOG_LEVEL` | 日志级别 | `INFO`（可选 DEBUG/WARNING/ERROR） |
| `Y2W_OSS_ENABLED` | 是否启用 OSS 直传 | `true` / `false`（默认 false） |
| `Y2W_OSS_BUCKET_NAME` | OSS Bucket 名称 | `y2w-fast` |
| `Y2W_OSS_ENDPOINT` | OSS Endpoint | `oss-cn-hangzhou.aliyuncs.com` |
| `Y2W_OSS_ACCESS_KEY_ID` | RAM 用户 AccessKey ID | `LTAI5tAi...` |
| `Y2W_OSS_ACCESS_KEY_SECRET` | RAM 用户 AccessKey Secret | `fHUFCM7G1...` |
| `Y2W_GUEST_DAILY_TASK_LIMIT` | 游客每日最大任务数 | `1`（默认，设为 0 则无限制） |
| `Y2W_GUEST_MAX_DURATION_SECONDS` | 游客单次最大处理时长（秒） | `600`（10 分钟，设为 0 则无限制） |
| `Y2W_QUOTA_DEFAULT_MONTHLY_LIMIT` | 正式用户月度配额（秒） | `18000`（5 小时） |
| `Y2W_QUOTA_GUEST_MONTHLY_LIMIT` | 游客月度配额（秒） | `3600`（1 小时） |
| `Y2W_RATE_PER_MINUTE` | 单用户每分钟最大任务数 | `3` |
| `Y2W_RATE_PER_HOUR` | 单用户每小时最大任务数 | `30` |
| `Y2W_RATE_PER_DAY` | 单用户每天最大任务数 | `60` |
| `Y2W_EMAIL_ENABLED` | 是否启用邮件告警 | `true` / `false` |
| `Y2W_EMAIL_SMTP_HOST` | SMTP 服务器地址 | `smtp.qq.com` |
| `Y2W_EMAIL_SMTP_PORT` | SMTP 端口 | `587` |
| `Y2W_EMAIL_USERNAME` | SMTP 发件邮箱 | `y2w-alert@qq.com` |
| `Y2W_EMAIL_PASSWORD` | SMTP 授权码（非邮箱密码） | `16位授权码` |
| `Y2W_EMAIL_FROM` | 邮件发送方地址 | `y2w-alert@qq.com` |
| `Y2W_EMAIL_TO` | 告警接收邮箱（逗号分隔） | `admin@qq.com` |
| `Y2W_SMS_ENABLED` | 是否启用短信验证 | `true` / `false` |
| `Y2W_SMS_ACCESS_KEY_ID` | 阿里云 RAM AccessKey ID | `LTAI5tAi...`（需授权 AliyunDypnsFullAccess） |
| `Y2W_SMS_ACCESS_KEY_SECRET` | 阿里云 RAM AccessKey Secret | `fHUFCM7G1...` |
| `Y2W_SMS_SIGN_NAME` | 短信签名（号码认证控制台预置） | `恒创联众` |
| `Y2W_SMS_TEMPLATE_CODE` | 短信模板 CODE（号码认证控制台预置） | `100001` |
| `Y2W_CAPTCHA_APP_KEY` | 阿里云验证码 2.0 身份标（prefix） | `1i9cuz` |
| `Y2W_CAPTCHA_SCENE_ID` | 阿里云验证码 2.0 场景 ID | `fgla28es` |

### 配置段说明

**服务器与端口**：`Y2W_SERVER_PORT` 单一变量同时控制后端监听端口、日志文件命名（`app_{port}.log`）和前端代理目标，实现开发/生产环境完全隔离。

**ASR**：固定使用豆包录音文件识别模型 2.0（`resource_id: volc.seedasr.auc`），扁平化三个配置项 `app_id` / `access_token` / `resource_id`，不再支持多模型切换。

**LLM**：通过 `Y2W_LLM_DEEPSEEK_MODEL` 可自由切换模型（如 `deepseek-v4-pro` / `deepseek-v4-flash`），无需修改代码或配置文件。

**游客限制**：游客用户每日可创建的转写任务数（`Y2W_GUEST_DAILY_TASK_LIMIT`，默认 1 次）、单次最大处理时长（`Y2W_GUEST_MAX_DURATION_SECONDS`，默认 600 秒/10 分钟）。每日限制在任务创建时校验（超限弹窗提示），时长限制在音频提取后、ASR 转写前校验（节约成本）。失败/取消的任务不计入每日配额。设置为 0 则不做限制。可通过 `guest_limits.enabled: false` 关闭整个游客限制功能。

**存储**：文件按 `uploads/` / `audio/` / `results/` + `logs/` 四类目录组织，启动时自动创建。所有数据文件按 `YYYY/MM/DD` 日期层级存储，便于运维管理。上传文件上限 5GB（`max_file_size_mb: 5000`），超过 50 分钟的音频自动切段处理。

## OSS 直传（可选）

当 VPS 带宽不足时，可开启 OSS 直传模式，文件通过浏览器直传阿里云 OSS，完全绕过 VPS 带宽瓶颈。

### 启用条件

在 `.env` 中配置 OSS 参数并将 `Y2W_OSS_ENABLED=true` 即可自动启用。未配置时自动回退传统上传，无需改代码。

### 上传流程

```
浏览器 → ① 请求 OSS 凭证 → 后端（API，几 KB）
浏览器 → ② PUT 文件至 OSS → 直传（用户宽带，不经过 VPS）
浏览器 → ③ 通知后端完成 → finalize-oss API
后端   → ④ 从 OSS 下载处理 → Windows 本机宽带
后端   → ⑤ 删除 OSS 文件（处理完即删，零存储成本）
```

### 安全说明

前端获取的 URL 中包含 `Signature` 参数，这是服务端用 AccessKey Secret 计算的 HMAC-SHA1 一次性令牌，有效期为 1 小时。AccessKey Secret 始终只在后端，前端不可见，无法反推。

### 详细配置

参见 `pri_doc/agent-workspace/skill-doc/接入阿里云oss指南.md`

## 双端口部署

项目支持开发与生产环境并行运行，互不影响。

| 维度 | 生产 | 开发 |
|------|------|------|
| 后端端口 | 3000 | 8001 |
| 前端端口 | 3000（同端口） | 3001（Vite HMR） |
| 前端服务 | FastAPI 挂载静态文件 | Vite Dev Server |
| 热重载 | 无 | 后端 `--reload` + 前端 HMR |
| Cookie 名称 | `y2w_token_3000` | `y2w_token_8001` |
| 日志文件 | `app_3000.log` | `app_8001.log` |

**生产模式自动检测**：`main.py` 启动时检查 `frontend/dist/` 是否存在且非空——存在则挂载 `StaticFiles` 并注册 SPA fallback 路由，否则跳过，由 Vite 开发服务器提供前端。

**Cookie 端口隔离**：Cookie 名称包含端口后缀（`y2w_token_{port}`），同一浏览器下开发和生产环境登录态完全隔离，互不干扰。

## 数据库

### 自动初始化

应用启动时按顺序自动执行以下步骤，无需手动操作：

1. 连接 MySQL 并执行 `CREATE DATABASE IF NOT EXISTS`
2. `Base.metadata.create_all()` 创建所有表
3. `_ensure_columns_exist()` 增量迁移——检测缺失列并 ALTER TABLE 补齐，兼容 ENUM 大小写修正及 UPLOADING 状态扩展
4. 初始化 TOP 超级管理员账号
5. 将历史无归属任务（`user_no IS NULL`）迁移至 TOP 用户

### 数据表

**transcribe_task（转写任务表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `user_no` | INT | 用户编号，关联 `sys_user` |
| `task_id` | VARCHAR(64) UNIQUE | 任务标识，格式 `y2w_{uuid_hex[:16]}` |
| `task_type` | ENUM('UPLOAD','URL') | 任务来源 |
| `source_url` | VARCHAR(1024) | 视频来源 URL |
| `smart_title` | VARCHAR(256) | AI 生成的智能标题 |
| `original_filename` | VARCHAR(256) | 上传文件：原始文件名；B 站链接：视频标题 |
| `file_path` | VARCHAR(512) | 原始文件路径 |
| `oss_key` | VARCHAR(512) | OSS 对象存储 key（OSS 直传模式使用） |
| `audio_path` | VARCHAR(512) | 提取的音频文件路径 |
| `result_path` | VARCHAR(512) | 结果目录路径 |
| `file_size` | BIGINT | 文件大小（字节） |
| `duration` | FLOAT | 音视频时长（秒） |
| `status` | ENUM('UPLOADING','PENDING','PROCESSING','COMPLETED','FAILED') | 任务状态 |
| `asr_model` | VARCHAR(64) | ASR 模型标识 |
| `error_message` | TEXT | 错误信息 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

**sys_user（用户表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `user_no` | INT UNIQUE | 用户编号（从 10001 递增，永不回收） |
| `username` | VARCHAR(64) UNIQUE | 登录账号 |
| `display_name` | VARCHAR(64) | 显示姓名 |
| `password_hash` | VARCHAR(256) | bcrypt 密码哈希 |
| `phone` | VARCHAR(20) | 绑定手机号 |
| `phone_verified` | TINYINT(1) | 手机号是否已验证 |
| `user_type` | ENUM('guest','user','admin','top') | 用户角色 |
| `status` | ENUM('active','disabled') | 账号状态 |
| `last_login_at` | DATETIME | 最后登录时间 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

**sys_user_session（用户会话表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `user_no` | INT | 关联用户编号 |
| `token` | VARCHAR(128) UNIQUE | 64 位随机 Token |
| `ip` | VARCHAR(45) | 登录 IP |
| `last_active_at` | DATETIME | 最后活跃时间（每次请求续期） |
| `created_at` | DATETIME | 创建时间 |

**user_quota（月度配额表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `user_no` | INT UNIQUE | 用户编号 |
| `monthly_limit_seconds` | INT | 月配额上限（秒），默认 18000 |
| `used_seconds` | INT | 当月已用（秒） |
| `period_year` | INT | 配额周期-年 |
| `period_month` | TINYINT | 配额周期-月 |
| `unlimited` | TINYINT(1) | 是否无限制（仅 TOP） |
| `updated_at` | DATETIME | 更新时间 |

**sms_code（短信验证码表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `phone` | VARCHAR(20) | 手机号 |
| `code` | VARCHAR(10) | 验证码 |
| `ip` | VARCHAR(45) | 发送时的客户端 IP |
| `expires_at` | DATETIME | 过期时间（5 分钟） |
| `used` | TINYINT(1) | 是否已使用（一次性） |
| `created_at` | DATETIME | 创建时间 |

**anomaly_log（异常行为日志表）：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | BIGINT (PK) | 自增主键 |
| `user_no` | INT | 关联用户编号 |
| `ip` | VARCHAR(45) | 关联 IP |
| `anomaly_type` | VARCHAR(64) | 异常类型（rapid_task / quota_exceed 等） |
| `detail` | TEXT | 异常详情 JSON |
| `email_sent` | TINYINT(1) | 是否已发送邮件告警 |
| `created_at` | DATETIME | 创建时间 |

## 账号体系

### 角色权限矩阵

| 功能 | 游客 | 正式用户 | 管理员 | TOP |
|------|:----:|:--------:|:------:|:---:|
| 创建任务 | ✓（限制） | ✓ | ✓ | ✓ |
| 操作自己的任务 | ✓ | ✓ | ✓ | ✓ |
| 查看/删除所有任务 | - | - | ✓ | ✓ |
| 游客转正 | ✓ | - | - | - |
| 修改显示名/密码 | - | ✓ | ✓ | ✓ |
| 禁用/启用用户 | - | - | ✓ | ✓ |
| 授权/取消管理员 | - | - | - | ✓ |
| 登录限制 | 任意 | 任意 | 任意 | 仅 localhost |

### 认证机制

- **Cookie Token**：登录后设置 `y2w_token_{port}` Cookie（HttpOnly、SameSite=Lax、30 天有效期，每次请求自动续期）
- **游客自动登录**：首次访问自动创建游客账号（`guest_` + 6 位随机串，user_no 从 10001 递增）
- **手机号验证码登录**：登录页支持"账号密码"和"手机号"两种方式切换，手机号+短信验证码一键登录
- **滑块验证码**：登录（含手机号登录）/注册/获取短信/重置密码/游客访问触发阿里云验证码 2.0 V3 滑块人机验证，通过后自动关闭弹窗
- **短信验证码**：注册/转正/绑定手机号/忘记密码需通过手机短信验证（阿里云号码认证服务，个人开发者可用）
- **手机号绑定**：非 TOP 用户必须绑定手机号才能享有正式用户权益，否则降级为游客配额
- **忘记密码**：登录页支持通过已认证手机号重置密码
- **会话限制**：TOP 用户仅允许 1 个活跃会话（新登录踢旧会话），普通用户上限 8 个
- **TOP 账号**：首次启动自动创建（`${Y2W_TOP_USERNAME}` / `${Y2W_TOP_PASSWORD}`），仅 localhost 可登录

## API 参考

### 转写任务

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/tasks/upload/init` | 初始化上传任务（创建 UPLOADING 状态，返回 task_id） |
| `POST` | `/api/tasks/upload/{task_id}/file` | 上传文件内容（64KB chunk 流式写入） |
| `POST` | `/api/tasks/url` | 创建视频网址提取任务 |
| `POST` | `/api/tasks/upload/{task_id}/finalize-oss` | OSS 直传完成后确认（仅 OSS 模式） |
| `POST` | `/api/tasks/{task_id}/cancel` | 取消任务（支持 uploading/pending/processing） |
| `GET` | `/api/tasks/list` | 任务列表（分页 + 状态筛选 + 权限隔离） |
| `GET` | `/api/tasks/{task_id}` | 任务详情（含转写文本、优化文本、时间轴） |
| `GET` | `/api/tasks/{task_id}/download/{format}` | 下载结果（txt/srt/md/json） |
| `DELETE` | `/api/tasks/{task_id}` | 删除任务及关联文件 |

### 认证

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/auth/captcha` | 获取验证码配置（aliyun captcha app_key/scene_id） |
| `POST` | `/api/auth/guest` | 游客访问 |
| `POST` | `/api/auth/login` | 账号密码登录（需滑块验证码） |
| `POST` | `/api/auth/login/phone` | 手机号验证码登录（需短信+滑块验证码） |
| `POST` | `/api/auth/register` | 注册正式用户（需短信+滑块验证码） |
| `POST` | `/api/auth/logout` | 退出登录 |
| `GET` | `/api/auth/me` | 获取当前用户信息（含配额+手机号绑定状态） |
| `POST` | `/api/auth/sms/send` | 发送短信验证码（需滑块验证码，60s/IP 限制） |
| `POST` | `/api/auth/reset-password` | 忘记密码（通过已认证手机号重置） |

### 用户管理

| 方法 | 路径 | 说明 |
|------|------|------|
| `PUT` | `/api/user/upgrade` | 游客转正式用户（需绑定手机号） |
| `PUT` | `/api/user/display-name` | 修改显示名 |
| `PUT` | `/api/user/password` | 修改密码 |
| `POST` | `/api/user/phone/bind` | 绑定手机号 |
| `GET` | `/api/user/quota` | 获取当前用户月度配额信息 |
| `GET` | `/api/user/list` | 用户列表（管理员/TOP） |
| `PUT` | `/api/user/type` | 设置用户类型（仅 TOP） |
| `PUT` | `/api/user/status` | 禁用/启用用户（管理员/TOP） |
| `PUT` | `/api/user/quota/reset` | 重置/调整用户月度配额（仅 TOP） |

## 日志系统

日志同时输出到控制台和文件，文件按服务端口隔离：

- **文件命名**：`app_{port}.log`（如 `app_3000.log`、`app_8001.log`），按日期分目录（`YYYY/MM/DD/`）
- **自动滚动**：单文件超过 10MB 自动轮转（`.1` → `.2` → ...），保留 5 个历史备份
- **编码**：UTF-8
- **配置项**：`Y2W_LOG_DIR`（目录）、`Y2W_LOG_LEVEL`（级别）

## 视频提取与 Cookie 策略

Bilibili 链接提取基于 yt-dlp `bestaudio` 纯音频流下载，采用三级 Cookie 反爬策略：

| 优先级 | 方式 | 说明 |
|--------|------|------|
| 1 | 配置 `Y2W_VIDEO_COOKIE_FILE` | 通过浏览器扩展导出 Netscape 格式 cookies.txt |
| 2 | 自动提取 Chrome cookies | Chrome 未运行时可用，通过 DPAPI 解密 + AES-256-GCM 解析 |
| 3 | 无 Cookie 兜底 | 部分视频可能因 HTTP 412 反爬失败 |

提取的 Chrome cookies 缓存 30 分钟（临时目录 `y2w_bilibili_cookies.txt`），缓存命中时直接复用。yt-dlp 配置了 30 秒 socket 超时和 10 次重试，提高 CDN 节点连接稳定性。

## 结果文件

每个任务完成后在 `{result_dir}/YYYY/MM/DD/{task_id}/` 下生成：

| 文件 | 内容 | 下载菜单 |
|------|------|----------|
| `transcript.txt` | ASR 原始转写纯文本 | 下载原始转写 |
| `optimized.txt` | LLM 优化后文本 | 下载优化文本 |
| `transcript.srt` | 标准 SRT 字幕格式 | 下载 SRT 字幕 |
| `utterances.json` | 带时间戳的逐句数据 | 下载 JSON |

## 前端页面

| 页面 | 路由 | 功能 |
|------|------|------|
| 登录页 | `/login` | 全屏居中卡片：漩涡 Logo、游客访问、登录/注册、算术验证码 |
| 首页 | `/` | 滑块式模式切换、两步异步上传、网址提取、任务列表（分页+状态标签+取消）、5 秒轮询 |
| 详情页 | `/task/:taskId` | 任务信息、处理中动画、三个视图切换（原始/优化/时间轴）、一键复制、四格式导出 |
| 个人主页 | `/profile` | 基本信息展示、游客转正、修改密码、用户管理面板（管理员可见） |

**全局 UI 特征**：黑绿深色主题（CSS Design Tokens）、毛玻璃效果全局覆盖（`backdrop-filter: blur()`）、SVG 漩涡花瓣图标动画（8s 慢旋 Logo / 2s 快旋 Loading）、三种状态标签旋转边框动效。

## 依赖清单

| 包名 | 用途 |
|------|------|
| `fastapi` | Web 框架 |
| `uvicorn[standard]` | ASGI 服务器 |
| `sqlalchemy` | ORM 数据库操作 |
| `pymysql` | MySQL 驱动 |
| `cryptography` | 连接加密 + Chrome Cookie 解密 |
| `python-multipart` | 文件上传解析 |
| `aiofiles` | 异步文件 I/O |
| `httpx` | 异步 HTTP 客户端 |
| `pydantic` | 数据验证与配置模型 |
| `volcengine-python-sdk` | 火山引擎 SDK |
| `pyyaml` | YAML 配置解析 |
| `yt-dlp` | 视频网站提取 |
| `bcrypt` | 密码哈希 |
| `oss2` | 阿里云 OSS Python SDK |
| `alibabacloud_dypnsapi20170525` | 阿里云号码认证服务·短信验证码 SDK |
| `alibabacloud_captcha20230305` | 阿里云验证码 2.0 服务端校验 SDK |
| `alibabacloud_tea_openapi` | 阿里云 OpenAPI 通用 SDK |

---

## 安全防护体系

v1.0.7 新增完整安全防线，从四个层面抵御恶意攻击：

### 入口层
- **滑块验证码**（阿里云验证码 2.0）：所有关键操作（登录/注册/获取短信/重置密码）均需通过人机验证，有效防止脚本攻击和自动化暴力破解
- **手机号强制绑定**：注册和游客转正必须认证手机号，未绑定手机号的正式用户自动降级为游客配额

### 配额层
- **月度免费时长上限**：正式用户 5 小时/月，游客 1 小时/月，每月 1 日自动刷新
- **分阶段检查**：任务创建时粗略检查（剩余>0），ASR 前进（拿到 duration 后）精确检查
- **TOP 用户豁免**：TOP 用户无任何限制

### 速率层
- **三级限流**：单用户每分钟 3 次、每小时 30 次、每天 60 次（均可配置）
- **短信防刷**：同手机号 60s 限发、同 IP 每小时 5 次、每天 10 次

### 监控层
- **异常行为检测**：高频任务检测（默认 1 分钟内超过 5 次视为异常）
- **邮件告警**：通过 SMTP 发送告警邮件，30 分钟内同类异常不重复通知
- **错误信息脱敏**：系统异常统一返回"处理异常，请稍后重试"，完整堆栈仅记录日志，防止敏感信息泄露

---

## 更新公告

详见 [更新公告.md](./更新公告.md)
