# Y2W — 音视频转文字工具

基于 FastAPI + Vue 3 的端到端语音转写平台。支持本地文件上传与 Bilibili 视频链接提取，通过豆包 ASR / y2w ASR（本地 SenseVoice）+ DeepSeek 大模型后处理，生成结构化文字结果。

在线试用：[https://www.ai-y2w.com/landing.html](https://www.ai-y2w.com/landing.html)

## 功能特性

- **双模输入**：本地音视频文件（mp4/avi/mkv/mov/mp3/wav/flac/m4a）或 Bilibili 链接，支持分享文案自动提取 URL
- **OSS 直传**：文件通过浏览器直传阿里云 OSS，绕过 VPS 带宽瓶颈；完成时由后端校验对象存在且大小一致
- **可靠直连上传**：默认按 5 MiB 顺序分片，支持失败自动重试、服务端落盘进度确认、原子完成与上传中取消
- **双 ASR 引擎**：豆包 ASR（火山引擎云端，高质量时间轴）/ y2w ASR（本地 SenseVoice，零成本，额度消耗仅 1/10），用户可自由切换
- **长音频分段**：超过 50 分钟自动 FFmpeg 切段（50min/段），逐段 ASR 后合并时间戳，最长支持 5 小时
- **LLM 文本优化**：DeepSeek 大模型修正标点、润色语句、智能分段，y2w ASR 结果额外进行错字校正
- **智能标题**：转写完成后自动生成 30 字以内中文摘要标题
- **多格式导出**：原始转写 / 优化文本下载为 DOCX 格式，SRT / JSON / MD 保持原格式
- **文档库**：收藏转写结果到个人文档库，支持搜索、分类、公开分享、书签收藏、审核机制，封面图片走 OSS 直传
- **任务笔记**：已完成任务可创建一篇 Markdown 笔记，支持实时预览、本地 `.md` 导入、下载、编辑与删除；公开文档库访问者可只读查看和下载
- **反馈中心**：用户可关联本人任务提交反馈、上传截图并持续查看管理员回复；管理员统一检索、回复和维护处理状态
- **账号体系**：游客自动登录、账号密码 / 手机号验证码登录、HttpOnly Cookie 认证
- **四级角色**：游客 / 正式用户 / 管理员 / TOP，权限逐级隔离
- **游客限制**：每日 1 次、单次最长 10 分钟（可配置），y2w ASR 不计次数，失败不计配额，右上角一键转正
- **手机号认证**：未绑定手机号的用户降级为游客配额
- **月度配额**：正式用户 5h/月，游客 1h/月，每月 1 日自动刷新；TOP 无限制
- **额度电池**：页头三档变色电池（绿/黄/红），实时显示额度使用情况
- **速率限制**：单用户每分钟 3 次 / 每小时 30 次 / 每天 60 次（可配置）
- **阿里云验证码 2.0**：登录/注册/获取短信/重置密码均需滑块人机验证
- **短信验证码**：基于阿里云号码认证（个人开发者可用），注册/转正/绑定/重置密码均需验证
- **错误脱敏**：系统异常统一返回通用提示，完整堆栈仅记录日志
- **异常监控**：高频任务检测 + 邮件告警，30 分钟内同类异常不重复
- **定时任务框架**：统一的后台定时任务管理，支持动态间隔，启动时立即执行一次
- **失败预警邮件**：系统异常导致的转写失败自动发送预警邮件，用户限制/取消类失败不预警
- **请求日志**：全量 API 请求记录（方法、路径、状态码、耗时、客户端 IP），4xx/5xx 自动升级为 WARNING
- **移动端适配**：首页、文档库弹窗、日期选择器全面响应式，≤640px 自动布局调整
- **任务取消**：支持 uploading / pending / processing 三种状态即时取消
- **任务重试**：失败任务一键重试，按原始 ASR 模型重试，URL 任务重新下载视频，上传任务复用已有文件
- **配额同步**：用户升级（游客转正、绑定手机号）后当月配额自动刷新，无需等到下月
- **管理员监控**：管理员可在任务列表查看每条任务归属用户

## 系统架构

```
         ┌───────────────────────┐     ┌───────────────────────┐
         │    火山引擎 ASR        │     │  SenseVoice ASR       │
         │  豆包录音文件识别 2.0   │     │  本地部署（y2w ASR）   │
         └───────────┬───────────┘     └───────────┬───────────┘
                     ▲                             ▲
┌──────────────────┐ │              ┌──────────────┴────────┐       ┌──────────────────┐
│   Vue 3 前端      │─┼──── ►       │   FastAPI 后端         │ ────► │   DeepSeek       │
│  Vite + Element   │─┼──── ◄       │   Python 3.14          │ ◄──── │   文本优化+标题   │
│  (开发 :3001)     │ │              │   (开发 :8001 / 生产:3000)│     └──────────────────┘
└────────┬─────────┘ │              └───────────┬─────────────┘
         │           │                          │
         │ OSS 直传  │                          │ 内网下载
         ▼           │                          ▼
┌────────────────┐   │               ┌──────────────────────┐
│  阿里云 OSS     │   │               │  本地存储              │
│  对象存储       │   │               │  uploads/audio/results│
└────────────────┘   │               └──────────────────────┘
                     │
               用户可选引擎
```

### 技术栈

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| 前端 | Vue 3 + Vite 6 + Element Plus 2 | Composition API，暗夜绿毛玻璃主题 |
| 后端 | FastAPI + Uvicorn | 异步 ASGI，内置 Swagger / ReDoc |
| 语音识别（云端） | 火山引擎 ASR v3 | 豆包模型 2.0，提交 + 轮询模式，支持逐句时间轴 |
| 语音识别（本地） | SenseVoice-Small + FunASR | y2w ASR，本地部署零成本，额度消耗 1/10，LLM 错字校正 |
| 文本优化 | DeepSeek Chat API | 可切换模型（默认 deepseek-v4-flash） |
| 音频处理 | FFmpeg 8.x | 视频提取音频（pcm_s16le / 16kHz / 单声道） |
| 视频提取 | yt-dlp | Bilibili 纯音频下载，三级 Cookie 策略 |
| 数据库 | MySQL 8.x + SQLAlchemy | 自动建库建表、增量列迁移 |
| 认证 | bcrypt + HttpOnly Cookie | 64 位随机 Token，端口隔离 |
| 存储 | 本地磁盘 + 阿里云 OSS | 按日期分层，OSS 直传绕过带宽瓶颈 |
| 文档生成 | python-docx | 下载时 TXT → DOCX 懒转换，含中文字体 |
| Markdown 笔记 | md-editor-v3 + DOMPurify | Markdown 编辑/预览，危险 HTML 与非安全 URL 清洗 |

## 项目结构

```
agent-y2w-py/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口：生命周期、CORS、日志、静态文件
│   │   ├── config.py             # Pydantic 配置模型 + YAML + ${ENV} 解析
│   │   ├── database.py           # 自动建库建表、列迁移、TOP 账号初始化
│   │   ├── exceptions.py         # BusinessException 自定义异常
│   │   ├── tasks/
│   │   │   ├── __init__.py       # 定时任务模块入口
│   │   │   ├── scheduler.py      # 任务调度器（统一注册表）
│   │   │   ├── stale_cleanup_task.py  # 过期任务清理（20s）
│   │   │   └── failure_alert_task.py  # 转写失败预警邮件（10min）
│   │   ├── models/
│   │   │   ├── task.py           # TranscribeTask（含 UPLOADING 状态）
│   │   │   ├── feedback.py       # 反馈会话、消息、截图与已读状态
│   │   │   ├── note.py           # TaskNote（任务单篇 Markdown 笔记）
│   │   │   ├── user.py           # SysUser / SysUserSession
│   │   │   ├── quota.py          # UserQuota 月度配额
│   │   │   ├── document.py       # DocLibrary / DocBookmark 文档库
│   │   │   ├── sms_code.py       # SmsCode 短信验证码
│   │   │   └── anomaly_log.py    # AnomalyLog 异常行为日志
│   │   ├── routers/
│   │   │   ├── task_router.py    # 任务 CRUD + 上传 + 下载 + 取消
│   │   │   ├── feedback_router.py # 反馈列表、会话、回复、附件与状态接口
│   │   │   ├── note_router.py    # 笔记 CRUD + Markdown 下载
│   │   │   ├── auth_router.py    # 登录/注册/游客/短信/验证码/重置密码
│   │   │   ├── user_router.py    # 用户管理/转正/配额
│   │   │   ├── document_router.py # 文档库 CRUD + 分享 + 审核
│   │   │   └── asr.py            # ASR 模型列表接口
│   │   └── services/
│   │       ├── task_service.py       # 核心转写流程编排
│   │       ├── feedback_service.py   # 反馈权限、未读、附件校验与序列化
│   │       ├── task_access_service.py # 任务所有者/公开文档库访问校验
│   │       ├── note_service.py       # 笔记保存、版本冲突与下载处理
│   │       ├── audio_service.py      # FFmpeg 音频提取/切分
│   │       ├── asr_service.py        # 火山引擎 ASR + ASR 工厂（双引擎调度）
│   │       ├── sensevoice_service.py # SenseVoice 本地 ASR（FunASR）
│   │       ├── llm_service.py        # DeepSeek 文本优化/标题生成/错字校正
│   │       ├── auth_service.py       # 认证与会话管理
│   │       ├── auth_utils.py         # bcrypt 密码哈希
│   │       ├── captcha_service.py    # 阿里云验证码 2.0 校验
│   │       ├── sms_service.py        # 阿里云号码认证·短信
│   │       ├── quota_service.py      # 月度配额管理（含 ASR 倍率）
│   │       ├── rate_limit_service.py # 速率限制
│   │       ├── anomaly_service.py    # 异常检测与告警
│   │       ├── email_service.py      # SMTP 邮件
│   │       ├── oss_service.py        # 阿里云 OSS 直传
│   │       ├── document_service.py   # 文档库管理
│   │       └── video_extractor_service.py  # yt-dlp 提取 + Cookie 策略
│   ├── config.yaml               # 主配置（敏感值通过 ${...} 引用环境变量）
│   ├── .env.example              # 环境变量模板
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.vue               # 全局布局（导航栏、用户菜单、401 监听）
│   │   ├── router/index.js       # 路由配置（含登录守卫）
│   │   ├── style.css             # 暗夜绿 Design Tokens + Element Plus 覆盖
│   │   ├── utils/
│   │   │   ├── api.js            # Axios 封装（withCredentials、401 分发）
│   │   │   ├── auth.js           # 全局认证状态（reactive）
│   │   │   └── captcha.js        # 阿里云验证码 2.0 工具
│   │   ├── views/
│   │   │   ├── HomeView.vue      # 首页：上传 + 网址提取 + 任务列表 + ASR 模型选择
│   │   │   ├── FeedbackView.vue  # 反馈中心：工单列表、对话、截图和管理员处理
│   │   │   ├── TaskDetailView.vue # 详情：结果展示 + 导出 + 复制 + 收藏到文档库
│   │   │   ├── DocLibraryView.vue # 文档库：搜索/筛选/批量操作
│   │   │   ├── DocLibraryDetailView.vue # 文档详情：查看/编辑/分享
│   │   │   ├── LoginView.vue     # 登录/注册（全屏独立页面）
│   │   │   └── ProfileView.vue   # 个人主页：转正/改密/用户管理
│   │   └── components/
│   │       └── TaskNotePanel.vue # Markdown 笔记编辑、预览、导入与下载
│   └── package.json
├── restart-dev.ps1                # 开发环境重启（8001 后端 + 3001 前端，含端口清理）
├── restart-prod.ps1               # 生产环境重启（从冻结包启动，端口 3000）
├── release.ps1                    # 发布（构建前端 + 冻结 + 重启生产）
└── start-services.bat             # 开机自启入口（WSL MySQL + nginx + frpc + y2w）
```

## 核心流程

### 任务状态机

```
UPLOADING ──► PENDING ──► PROCESSING ──► COMPLETED
    │              │             │
    └──────────────┼─────────────┘
                   ▼
                FAILED ────────────► (重试 → PENDING, 重新进入处理链路)
```

### 处理链路

```
用户输入（文件 / 网址）+ 选择 ASR 模型
  │
  ├── OSS 直传：浏览器 PUT → OSS → 后端下载处理 → 删除 OSS 文件
  ├── 直连上传：5 MiB 顺序分片 → 服务端确认落盘 → 原子完成
  └── 网址提取：yt-dlp 下载音频流（Cookie 反爬）
  │
  ▼
FFmpeg 音频提取（pcm_s16le / 16kHz / 单声道）
  │
  ▼
ffprobe 时长检测 → 游客时长校验（豆包 ASR）/ 跳过（y2w ASR）
  │
  ▼
ASR 语音识别（按用户选择的引擎）：
  ├── 豆包 ASR：云端提交 → 5s 轮询 → 结果（含逐句时间轴）
  └── y2w ASR：本地 SenseVoice 推理 → 结果 + DeepSeek 错字校正
  │
  ▼
≤50min：单文件 ASR → 结果
>50min：FFmpeg 切段 → 逐段 ASR → 合并时间戳
  │
  ▼
DeepSeek 智能标题 → 文本优化（非关键步骤）
  │
  ▼
保存结果（txt/srt/md/json） → 扣减配额（y2w ASR 按 0.1 倍率） → COMPLETED
```

> 转写处理通过 `BackgroundTasks` + `asyncio.ensure_future()` 异步执行。pipeline 启动时自动创建 asyncio guardian，每 10 秒更新后台心跳，结束时取消。上传任务只在服务端观察到落盘字节变化（OSS 为浏览器上报字节单调增长）时刷新存活时间，重复空心跳不能续命；默认连续 300 秒无上传进展才标记 FAILED。`PENDING/PROCESSING` 仍使用后台 guardian 的 60 秒阈值。前端每 5 秒静默轮询，行级 diff 更新。

### 任务笔记

- 仅已完成任务开放笔记功能，每个任务最多一篇 Markdown 笔记。
- 正文以 UTF-8 文本保存在 MySQL `task_note.content`，下载时动态生成 `.md` 响应，不在服务器额外保存笔记文件。
- 创建、编辑、删除仅允许任务所有者；公开且审核通过的文档库访问者可以只读查看和下载。
- 保存和删除携带 `version` 乐观锁，多个页面同时编辑时会阻止旧版本覆盖新内容。
- 本地 `.md` 导入只在浏览器读取为文本；Markdown 预览通过 DOMPurify 清洗危险 HTML、事件属性及非安全链接。

### 反馈中心

- 普通用户只能查看自己的反馈；管理员和 TOP 可查看全部反馈、按编号/任务/用户检索并修改处理状态。
- 新建反馈可关联本人任务，服务端保存提交时的任务标题、状态、ASR 模型和脱敏错误快照，便于后续排查。
- 会话支持增量轮询、已读位置和全局未读角标；状态在“待管理员回复 / 待用户回复 / 已解决”之间流转。
- 每条消息最多上传 3 张 JPEG/PNG/WebP 截图，默认单张不超过 5 MiB；后端校验真实图片格式、像素数和存储路径。
- 新反馈创建后可发送一次邮件提醒；“联系管理员”弹窗可展示配置的微信号与二维码。

## 快速开始

### 环境要求

| 依赖 | 版本 | 用途 |
|------|------|------|
| Python | 3.10+ | 后端 |
| Node.js | 18+ | 前端构建 |
| MySQL | 8.0+ | 数据持久化 |
| FFmpeg | 任意 | 音频提取与转码 |

### 1. 配置

```bash
cd backend
cp .env.example .env   # 编辑 .env 填入实际配置
```

### 2. 安装依赖

```bash
# 后端
cd backend
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
# .venv\Scripts\activate    # Windows
pip install -r requirements.txt

# 前端
cd frontend
npm install
```

### 3. 启动

```powershell
# 开发环境（一键启动，自动清理旧端口进程）
.\restart-dev.ps1       # localhost:3001（前端） + localhost:8001（后端）

# 生产环境（从冻结包启动，端口 3000）
.\restart-prod.ps1      # localhost:3000

# 发布 + 部署（构建前端 + 冻结 + 重启生产）
.\release.ps1           # localhost:3000
```

### 4. 访问

| 环境 | 前端 | API 文档 |
|------|------|----------|
| 开发 | http://localhost:3001 | http://localhost:8001/docs |
| 生产 | http://localhost:3000 | http://localhost:3000/docs |

## 配置体系

双层配置：`config.yaml` 定义结构与默认值 → `${ENV_VAR}` 占位符从 `.env` 或系统环境变量解析。优先级：系统环境变量 > `.env` > 默认值。

### 环境变量

| 变量名 | 说明 | 示例 |
|--------|------|------|
| `Y2W_SERVER_PORT` | 服务端口（控制日志文件名和 Cookie 名称） | `3000` |
| `Y2W_DB_HOST` | MySQL 主机 | `127.0.0.1` |
| `Y2W_DB_PORT` | MySQL 端口 | `3306` |
| `Y2W_DB_USERNAME` | MySQL 用户名 | `root` |
| `Y2W_DB_PASSWORD` | MySQL 密码 | — |
| `Y2W_DB_DATABASE` | 数据库名 | `y2w` |
| `Y2W_STORAGE_BASE_PATH` | 文件存储根目录 | `/data` |
| `Y2W_UPLOAD_CHUNK_SIZE_MB` | 直连上传分片大小（MiB） | `5` |
| `Y2W_UPLOAD_CHUNK_MAX_RETRIES` | 单个直连分片最大重试次数 | `3` |
| `Y2W_UPLOAD_STALE_TIMEOUT_SECONDS` | 上传连续无字节进展的失败阈值 | `300` |
| `Y2W_ASR_APP_ID` | 火山引擎 APP ID | — |
| `Y2W_ASR_ACCESS_TOKEN` | 火山引擎 Access Token | — |
| `Y2W_SENSEVOICE_MODEL_PATH` | SenseVoice 模型路径（y2w ASR） | `iic/SenseVoice-Small` |
| `Y2W_SENSEVOICE_DEVICE` | SenseVoice 推理设备 | `cpu` / `cuda` |
| `Y2W_LLM_DEEPSEEK_API_BASE` | DeepSeek API 地址 | `https://api.deepseek.com/v1` |
| `Y2W_LLM_DEEPSEEK_API_KEY` | DeepSeek API Key | `sk-xxx` |
| `Y2W_LLM_DEEPSEEK_MODEL` | DeepSeek 模型 | `deepseek-v4-flash` |
| `Y2W_FFMPEG_PATH` | FFmpeg 可执行文件路径 | `ffmpeg` |
| `Y2W_VIDEO_COOKIE_FILE` | Bilibili cookies.txt 路径（可选） | — |
| `Y2W_LOG_DIR` | 日志目录 | `/var/log/y2w` |
| `Y2W_LOG_LEVEL` | 日志级别 | `INFO` |
| `Y2W_OSS_ENABLED` | 启用 OSS 直传 | `true` / `false` |
| `Y2W_OSS_BUCKET_NAME` | OSS Bucket | `y2w-fast` |
| `Y2W_OSS_ENDPOINT` | OSS Endpoint | `oss-cn-hangzhou.aliyuncs.com` |
| `Y2W_OSS_ACCESS_KEY_ID` | RAM 用户 AccessKey ID | — |
| `Y2W_OSS_ACCESS_KEY_SECRET` | RAM 用户 AccessKey Secret | — |
| `Y2W_GUEST_DAILY_TASK_LIMIT` | 游客每日最大任务数 | `1` |
| `Y2W_GUEST_MAX_DURATION_SECONDS` | 游客单次最大时长（秒） | `600` |
| `Y2W_QUOTA_DEFAULT_MONTHLY_LIMIT` | 正式用户月度配额（秒） | `18000` |
| `Y2W_QUOTA_GUEST_MONTHLY_LIMIT` | 游客月度配额（秒） | `3600` |
| `Y2W_RATE_PER_MINUTE` | 每分钟最大任务数 | `3` |
| `Y2W_RATE_PER_HOUR` | 每小时最大任务数 | `30` |
| `Y2W_RATE_PER_DAY` | 每天最大任务数 | `60` |
| `Y2W_EMAIL_ENABLED` | 启用邮件告警 | `true` / `false` |
| `Y2W_EMAIL_SMTP_HOST` | SMTP 服务器 | `smtp.example.com` |
| `Y2W_EMAIL_SMTP_PORT` | SMTP 端口 | `587` |
| `Y2W_EMAIL_USERNAME` | SMTP 用户名 | — |
| `Y2W_EMAIL_PASSWORD` | SMTP 授权码 | — |
| `Y2W_EMAIL_FROM` | 发件地址 | — |
| `Y2W_EMAIL_TO` | 收件地址（逗号分隔） | — |
| `Y2W_FEEDBACK_ADMIN_WECHAT` | 反馈中心展示的管理员微信号 | — |
| `Y2W_SMS_ENABLED` | 启用短信验证 | `true` / `false` |
| `Y2W_SMS_ACCESS_KEY_ID` | 阿里云 RAM AccessKey ID | — |
| `Y2W_SMS_ACCESS_KEY_SECRET` | 阿里云 RAM AccessKey Secret | — |
| `Y2W_SMS_SIGN_NAME` | 短信签名 | `签ming` |
| `Y2W_SMS_TEMPLATE_CODE` | 短信模板 CODE | `100001` |
| `Y2W_CAPTCHA_APP_KEY` | 验证码 2.0 身份标 | — |
| `Y2W_CAPTCHA_SCENE_ID` | 验证码 2.0 场景 ID | — |
| `Y2W_TOP_USERNAME` | TOP 超级管理员用户名 | `${Y2W_TOP_USERNAME}` |
| `Y2W_TOP_PASSWORD` | TOP 超级管理员密码 | — |

### 关键配置说明

- **端口隔离**：`Y2W_SERVER_PORT` 同时控制监听端口、Cookie 名称（`y2w_token_{port}`）、日志文件名（`app_{port}.log`），开发和生产环境完全隔离。
- **ASR**：双引擎可选 —— 豆包 ASR（火山引擎云端）和 y2w ASR（本地 SenseSense），用户在首页自由切换，偏好自动保存。
- **y2w ASR**：本地部署 SenseVoice-Small，零 API 成本，额度消耗仅为豆包的 1/10。游客使用 y2w ASR 不计入每日次数限制。
- **LLM**：通过 `Y2W_LLM_DEEPSEEK_MODEL` 切换模型，无需改代码。
- **游客限制**：`guest_limits.enabled: false` 可整体关闭，各项阈值可独立设 0 取消限制。
- **存储**：文件按 `YYYY/MM/DD/{task_id}/` 层级组织，上传上限 5GB。
- **直连上传**：默认 5 MiB/片、单片最多重试 3 次；无进展阈值只判断连续停滞时间，不限制总上传时长。
- **文档库**：转写结果可收藏到个人文档库，支持公开分享和书签收藏。
- **反馈中心**：截图保存在 `{base_path}/feedback/YYYY/MM/DD/{feedback_no}/`，管理员微信号通过环境变量配置。

## 双端口部署

| 维度 | 生产 | 开发 |
|------|------|------|
| 后端端口 | 3000 | 8001 |
| 前端端口 | 3000（同端口） | 3001（Vite HMR） |
| 前端服务 | FastAPI 挂载静态文件 | Vite Dev Server |
| 热重载 | 无 | 后端 `--reload` + 前端 HMR |
| Cookie | `y2w_token_3000` | `y2w_token_8001` |

生产模式自动检测：`main.py` 发现 `frontend/dist/` 存在且非空时挂载 `StaticFiles` 并注册 SPA fallback。

## OSS 直传（可选）

浏览器直传阿里云 OSS，完全绕过 VPS 带宽瓶颈。音视频文件和文档库封面均支持。

```
浏览器 → 请求 OSS 凭证（几 KB）→ 后端
浏览器 → PUT 文件至 OSS（用户带宽，不经过 VPS）
浏览器 → 通知后端完成（finalize-oss API / oss_cover_key）
后端   → 从 OSS 下载处理 → 删除 OSS 文件
```

配置 `.env` 中 OSS 参数并将 `Y2W_OSS_ENABLED=true` 即可启用。未配置自动回退传统上传。前端获取的签名 URL 中含 HMAC-SHA1 一次性令牌（1 小时有效），AccessKey Secret 仅在服务端。

## 数据库

启动时自动执行：`CREATE DATABASE IF NOT EXISTS` → `create_all()` → 增量列迁移（ENUM 修正、`UPLOADING` 状态扩展）→ TOP 账号初始化 → 历史任务归属迁移。连接池默认 `pool_size=15, max_overflow=30`（上限 45），支持 3+ 并发任务。

### 核心表

**transcribe_task** — `task_id`、`user_no`、`smart_title`、`original_filename`、`asr_model`、`status`（ENUM: UPLOADING/PENDING/PROCESSING/COMPLETED/FAILED）、`upload_received_bytes`、`duration`、`error_message`、`alerted`

**sys_user** — `user_no`（10001+）、`username`、`password_hash`（bcrypt）、`phone`、`phone_verified`、`default_asr_model`、`user_type`（guest/user/admin/top）

**sys_user_session** — `token`（64 位随机）、`ip`、`last_active_at`（每次请求续期）

**user_quota** — `monthly_limit_seconds`、`used_seconds`、`period_year/month`、`unlimited`（TOP 豁免）

**doc_library** — `user_no`、`task_id`、`title`、`is_public`、`review_status`（pending/approved/rejected）、`share_token`

**doc_bookmark** — `user_no`、`library_id`（UNIQUE 约束）

**sms_code** — `phone`、`code`、`expires_at`（5 分钟）、`used`（一次性）

**anomaly_log** — `anomaly_type`、`detail`（JSON）、`email_sent`

**user_feedback / feedback_message / feedback_attachment / feedback_read_state** — 反馈主题、增量会话、截图元数据和用户已读位置

## 账号体系

### 角色权限

| 功能 | 游客 | 用户 | 管理员 | TOP |
|------|:----:|:----:|:------:|:---:|
| 创建任务 | ✓ 限制 | ✓ | ✓ | ✓ |
| 操作自己的任务 | ✓ | ✓ | ✓ | ✓ |
| 查看/删除所有任务 | — | — | ✓ | ✓ |
| 游客转正 | ✓ | — | — | — |
| 修改显示名/密码 | — | ✓ | ✓ | ✓ |
| 禁用/启用用户 | — | — | ✓ | ✓ |
| 授权/取消管理员 | — | — | — | ✓ |
| 登录限制 | 任意 | 任意 | 任意 | localhost only |

### 认证要点

- HttpOnly + SameSite=Lax Cookie，30 天有效期，每次请求自动续期
- 首次访问自动创建游客账号（`guest_` + 6 位随机串）
- 手机号验证码登录（阿里云号码认证，个人开发者可用）
- 阿里云验证码 2.0 滑块人机验证覆盖所有敏感操作
- 非 TOP 用户必须绑定手机号，否则降级为游客配额
- TOP 仅 1 个活跃会话，普通用户上限 8 个
- 忘记密码可通过已认证手机号重置

## API 参考

### 转写任务

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/tasks/upload/init` | 初始化上传任务 |
| `POST` | `/api/tasks/upload/{task_id}/chunk` | 顺序上传一个直连分片 |
| `POST` | `/api/tasks/upload/{task_id}/complete` | 校验文件大小并原子完成直连上传 |
| `POST` | `/api/tasks/upload/{task_id}/file` | 兼容旧客户端的整文件流式上传 |
| `POST` | `/api/tasks/url` | 创建网址提取任务 |
| `POST` | `/api/tasks/upload/{task_id}/finalize-oss` | OSS 直传完成确认 |
| `POST` | `/api/tasks/{task_id}/heartbeat` | 上报上传字节进度（不接受空进度续命） |
| `POST` | `/api/tasks/{task_id}/cancel` | 取消任务 |
| `POST` | `/api/tasks/{task_id}/retry` | 重试失败的任务 |
| `GET` | `/api/tasks/list` | 任务列表（分页 + 筛选 + 权限隔离） |
| `GET` | `/api/tasks/{task_id}` | 任务详情（含转写文本、时间轴） |
| `GET` | `/api/tasks/{task_id}/download/{format}` | 下载结果（`txt`/`optimized` → DOCX, `srt`/`md`/`json`） |
| `DELETE` | `/api/tasks/{task_id}` | 删除任务及关联文件 |

### 认证

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/auth/guest` | 游客访问 |
| `POST` | `/api/auth/login` | 账号密码登录 |
| `POST` | `/api/auth/login/phone` | 手机号验证码登录 |
| `POST` | `/api/auth/register` | 注册正式用户 |
| `POST` | `/api/auth/logout` | 退出登录 |
| `GET` | `/api/auth/me` | 当前用户信息 |
| `POST` | `/api/auth/sms/send` | 发送短信验证码 |
| `POST` | `/api/auth/reset-password` | 通过手机号重置密码 |

### 用户管理

| 方法 | 路径 | 说明 |
|------|------|------|
| `PUT` | `/api/user/upgrade` | 游客转正 |
| `PUT` | `/api/user/display-name` | 修改显示名 |
| `PUT` | `/api/user/password` | 修改密码 |
| `POST` | `/api/user/phone/bind` | 绑定手机号 |
| `GET` | `/api/user/quota` | 查询月度配额 |
| `PUT` | `/api/user/default-asr-model` | 设置默认 ASR 模型偏好 |
| `GET` | `/api/user/list` | 用户列表（管理员/TOP） |
| `PUT` | `/api/user/type` | 设置用户类型（TOP） |
| `PUT` | `/api/user/status` | 禁用/启用用户 |
| `PUT` | `/api/user/quota/reset` | 重置用户配额（TOP） |

### ASR

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/asr/models` | 获取可用 ASR 模型列表 |

### 反馈中心

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/api/feedback` | 分页查询本人反馈；管理员可查询全部 |
| `POST` | `/api/feedback` | 新建反馈并可附带任务和截图 |
| `GET` | `/api/feedback/unread-count` | 获取当前用户反馈未读总数 |
| `GET` | `/api/feedback/my-tasks` | 获取本人可关联任务 |
| `GET` | `/api/feedback/{feedback_no}` | 获取反馈详情 |
| `GET` | `/api/feedback/{feedback_no}/messages` | 增量获取会话消息 |
| `POST` | `/api/feedback/{feedback_no}/messages` | 回复反馈并可附带截图 |
| `PUT` | `/api/feedback/{feedback_no}/read` | 更新最后已读消息 |
| `PATCH` | `/api/feedback/{feedback_no}/status` | 管理员修改处理状态 |

### 文档库

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/documents/cover/oss-upload-url` | 获取封面预签名上传 URL |
| `POST` | `/api/documents/libraries` | 创建文档库（支持 `cover` 或 `oss_cover_key`） |
| `PUT` | `/api/documents/libraries/{lib_id}` | 编辑文档库 |
| `GET` | `/api/documents/libraries` | 我的文档库列表 |
| `POST` | `/api/documents/libraries/{lib_id}/items` | 添加文档条目 |
| `PUT` | `/api/documents/items/{item_id}` | 编辑文档条目 |
| `DELETE` | `/api/documents/items/{item_id}` | 删除文档条目 |
| `GET` | `/api/documents` | 获取文档列表（搜索 + 分页） |
| `POST` | `/api/documents/{doc_id}/bookmark` | 收藏公开文档到书签 |
| `GET` | `/api/documents/shared/{token}` | 通过分享链接访问公开文档 |

## 结果文件与下载

每个任务完成后在 `{result_dir}/YYYY/MM/DD/{task_id}/` 下生成：

| 文件 | 内容 |
|------|------|
| `transcript.txt` | ASR 原始转写纯文本 |
| `optimized.txt` | LLM 优化后文本 |
| `transcript.srt` | 标准 SRT 字幕 |
| `transcript.md` | Markdown 格式（含原始+优化文本） |
| `utterances.json` | 带时间戳的逐句数据 |

点击"下载原始转写"或"下载优化文本"时，后端自动将对应 TXT 转换为 DOCX（等线字体），并缓存。后续下载直接返回缓存。下载文件命名规则：`{原始标题}_原始转写.docx` / `{原始标题}_优化文本.docx` / `{原始标题}_字幕.srt` / `{原始标题}_时间轴.json` / `{原始标题}_转写结果.md`。

> Windows 文件名非法字符（`<>:"/\|?*`）在视频标题中会被自动替换为下划线，避免 FFmpeg/DOCX 写入失败。

## 视频提取策略

Bilibili 链接使用 yt-dlp `bestaudio` 纯音频流下载，三级 Cookie 反爬：

| 优先级 | 方式 |
|--------|------|
| 1 | `Y2W_VIDEO_COOKIE_FILE` 配置的 cookies.txt |
| 2 | Chrome cookies 自动提取（DPAPI 解密，仅 Windows） |
| 3 | 无 Cookie 兜底 |

提取的 Chrome cookies 缓存 30 分钟。yt-dlp 配置 30s socket 超时 + 10 次重试。

## 日志系统

- 文件命名：`app_{port}.log`，按日期分目录（`YYYY/MM/DD/`）
- 自动轮转：单文件超 10MB 自动轮转（`.1` → `.2` → ...），保留 5 个备份
- 编码：UTF-8
- 配置：`Y2W_LOG_DIR` / `Y2W_LOG_LEVEL`
- **结构化日志**：所有日志自动携带 `request_id`（8 位短 UUID）和 `user_no`，格式：`[a3f7c1b2 user=10136]`
- **请求日志**：HTTP 中间件自动记录每个 API 请求 — `METHOD /path -> STATUS (耗时ms) [客户端IP]`，4xx/5xx 使用 WARNING 级别
- **流水线日志**：转写各阶段（音频提取、ASR、LLM 优化）均有结构化日志，后台任务用 task_id 追踪
- **异常日志**：全局异常处理器确保所有异常（HTTP/业务/系统）记录到日志，系统异常带完整堆栈
- **grep 排查**：`grep "a3f7c1b2" app_8001.log` 可追踪单次请求完整链路；`grep "user=10136"` 可查看某用户所有操作

## 安全防护

- **入口层**：阿里云验证码 2.0 滑块，所有关键操作均需人机验证
- **配额层**：月度免费时长上限（正式用户 5h/月，游客 1h/月），每月 1 日刷新
- **速率层**：三级限流（分钟/小时/天）+ 短信防刷（60s/IP/天）
- **监控层**：高频任务检测 + 邮件告警，30 分钟内同类不重复；转写失败预警邮件（10分钟检查一次）
- **错误脱敏**：统一返回通用提示，完整堆栈仅记录日志

## 依赖

| 包 | 用途 |
|----|------|
| `fastapi` + `uvicorn[standard]` | Web 框架与服务器 |
| `sqlalchemy` + `pymysql` | ORM + MySQL 驱动 |
| `python-docx` | DOCX 文档生成（下载时懒转换） |
| `volcengine-python-sdk` | 火山引擎 ASR SDK |
| `funasr` + `torch` | SenseVoice 本地 ASR 推理（y2w ASR） |
| `httpx` | 异步 HTTP 客户端 |
| `yt-dlp` | 视频网站提取 |
| `bcrypt` | 密码哈希 |
| `oss2` | 阿里云 OSS SDK |
| `alibabacloud_dypnsapi20170525` | 阿里云号码认证·短信 |
| `alibabacloud_captcha20230305` | 阿里云验证码 2.0 |
| `alibabacloud_tea_openapi` | 阿里云 OpenAPI 通用 |
| `pydantic` + `pyyaml` | 数据验证 + 配置解析 |
| `cryptography` | 连接加密 + Chrome Cookie 解密 |
| `python-multipart` + `aiofiles` | 文件上传 + 异步 I/O |

## 更新公告

### v1.0.29 — 智能标题重试 + 额度规则弹窗 + Landing 页全面改版

**新功能**
- **智能标题重试**：任务列表中已完成但缺少智能标题的任务，现在可以点击"重试"按钮重新生成（后台异步调用 LLM，前端轮询结果）
- **额度规则弹窗**：点击页头电池组件可查看用户额度对比表（游客 vs 正式用户）和 ASR 引擎对比表（豆包 vs Y2W），一眼看清额度消耗差异

**Landing 页改版**
- CSS 变量全面对齐 UI 设计规范（`--y2w-` 命名空间），新增液体玻璃卡片 hover 效果
- 新增「双引擎语音识别」板块，对比豆包 ASR 与 Y2W ASR 的特点
- 新增「适用场景」板块（会议录音、视频字幕、网课笔记、播客转录、B 站二创、语音归档）
- 新增「额度与定价」板块，表格展示游客 / 注册用户 / Y2W ASR 的额度差异
- 按钮、导航栏、FAQ 等全面升级为液体玻璃风格，优化移动端响应式

**修复 & 优化**
- 后端所有 httpx 客户端显式设置 `proxy=None`，避免系统代理干扰 ASR / LLM 请求
- 文档库弹窗样式清理，移除重复的 CSS 规则（`.doc-dialog-footer` 相关）
- 新增维护页面 `maintenance.html`
