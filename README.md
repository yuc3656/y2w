# Y2W — 音视频转文字平台

Y2W 是一套基于 FastAPI 与 Vue 3 的音视频转写平台。它支持上传本地音视频或提交 Bilibili 链接，完成音频提取、ASR 转写、LLM 文本优化、智能标题生成，并提供任务管理、文档库、连续阅读、阅读历史、Markdown 笔记和用户反馈等能力。

在线体验：[https://www.ai-y2w.com/landing.html](https://www.ai-y2w.com/landing.html)

## 核心能力

- 本地上传：支持 `mp4`、`avi`、`mkv`、`mov`、`mp3`、`wav`、`flac`、`m4a`。
- 链接转写：使用 yt-dlp 提取 Bilibili 音频，并采用配置文件、Chrome、无 Cookie 的三级降级策略。
- 双 ASR 引擎：可选火山引擎豆包录音文件识别或本地 SenseVoice（界面名称为 y2w ASR）；Faster-Whisper 已预留实现，但默认不开放。
- 文本后处理：通过可配置的 OpenAI 兼容 LLM 接口进行标点修复、段落整理和智能标题生成。当前默认提供商为 DeepSeek。
- 大文件上传：支持服务端顺序分片上传、失败重试、落盘进度确认、上传取消、浏览器直传阿里云 OSS，以及经家庭宽带 IPv6 直连上传（绕过云服务器带宽，IPv4 用户自动回退）。
- 结果管理：提供原始转写、优化文本、时间轴视图以及 DOCX、SRT、Markdown、JSON 导出。
- 内容沉淀：支持任务 Markdown 笔记、个人/共享文档库、收藏、排序和审核；公共文档库、公开转写正文与笔记允许无账号浏览。
- 连续阅读：从文档集进入任务后保留当前排序和文档位置，可通过悬浮快捷栏打开文档目录或切换上一篇/下一篇；文档目录支持按标题和简介搜索。
- 全屏阅读模式：笔记、优化文本、原始转写都能一键进入全屏无干扰阅读，支持正文字号、段落对齐（左/中/右）、行宽三档、主题切换与工具条收起；章节目录仅笔记具备，偏好写入账号配置、跨设备跟随。
- 阅读历史：自动记录登录用户最近阅读的文档，同一文档按最近阅读时间更新并最多保留 100 条；页眉可通过悬浮或点击快速查看，完整页面支持标题、描述和时间范围搜索。
- 全文搜索：统一检索公开文档、本人文档和本人未归档转写的标题、描述、优化正文与原始正文；管理员/TOP 可检索全部内容，结果展示命中高亮和正文上下文预览。
- 外观主题：内置暗夜、石墨、阅读、护眼、亮白五套主题，默认「阅读」；选择写入账号配置、跨设备跟随，页眉与个人主页两处入口实时同步，首屏由内联脚本在样式表之前贴主题，不会闪白。
- 账号与运营：支持匿名访客以及游客、正式用户、管理员、TOP 四级账号角色；需要个人数据或写操作时才提示登录，并提供配额、速率限制、短信/验证码认证、反馈中心和失败告警。
- 并发队列：转写任务超过并发上限后进入“排队中”，默认同时执行 10 个任务，其余任务按信号量放行。

### 直连上传加速

大文件上传的分片数据可以经家庭宽带的公网 IPv6 直连上传，绕过云服务器 3M 出口带宽；页面、接口与结果下载仍走原有链路，用户看到的域名和操作方式不变。

- 上传初始化时后端下发带签名 token 的直连基地址（`direct_upload_base`，形如 `https://www.ai-y2w.com:8443/api/tasks/upload/{id}`），token 绑定单个任务、3 小时有效。
- 前端先用直连地址上传第 0 片（15 秒探活）：成功则所有分片走直连；失败（无 IPv6、家宽离线、地址失效）立即回退 `/api/tasks/upload/{id}/chunk` 原链路。
- 直连端点仅接受 token 鉴权（跨端口请求不带 Cookie），原有 Cookie 上传路径保持兼容。
- 家庭 IPv6 为动态地址，由云解析 AAAA 记录（TTL 600）+ DDNS 脚本维护；地址变更后最长 10 分钟旧记录失效，期间自动回退云服务器，不影响可用性。
- 相关环境变量：`Y2W_UPLOAD_DIRECT_BASE`（直连基地址，留空即关闭）、`Y2W_UPLOAD_DIRECT_SIGNING_SECRET`（token 签名密钥）。

### 文档集连续阅读

- 阅读快捷栏在所有任务详情页都可用，但每个入口按实际情况出现：文档目录与上一篇/下一篇只在从文档集进入时提供，非文档集页面只保留阅读模式开关与换边（有笔记时多一颗笔记目录）。
- 任务内容按“笔记 → 优化文本 → 原始转写 → 逐句时间轴”排列，并默认展示当前文档最靠前的可用内容。
- 切换上一篇或下一篇时优先保持当前 Tab；当前文档缺少该内容时，按上述优先级自动降级。
- 文档目录一次加载当前合集的轻量条目，沿用进入合集时的排序，支持按标题和简介即时搜索。
- 快捷栏默认展开但保持半透明：PC 端纵向悬浮在左侧，移动端横向悬浮在右下角；收起后只保留低干扰的圆角把手。
- Markdown 笔记可生成 H1～H4 章节目录，点击章节会平滑定位并同步高亮；任务没有笔记时目录入口不出现，笔记没有标题时显示空状态。
- 切换文档、编辑笔记和离开页面继续沿用未保存内容保护，避免连续阅读时误丢草稿。

### 全屏阅读模式

- 三种内容共用同一个浮层：笔记、优化文本、原始转写。入口有三处 —— 笔记阅读态工具栏、优化文本 / 原始转写标签页的悬浮操作条、阅读快捷栏上的开关（按当前标签决定打开哪种内容，标签是逐句时间轴时按 笔记 → 优化文本 → 原始转写 回退）。
- 打开任何一种内容都会先把标签页切到对应那一页，退出后落在同一份正文上；笔记编辑态不提供入口，那边已有编辑器的全屏。
- 浮层独占整个视口并同时锁定页面滚动，退出后焦点回到入口按钮；Esc 可随时退出，全程只读，不改动任何原文。
- 浮层只渲染一份 Markdown：优化文本和原始转写先经 `utils/plainText.js` 转成 Markdown，因此三种内容的排版能力完全一致。
- 纯文本排版：后端"一句一行 + 段落间空行"的排版在 Markdown 里会折叠成连贯段落，读起来与优化文本一致；行首的 `#`、`>`、`-`、`1.`、三反引号会被转义，避免一句转写被当成标题或列表吞掉后文。
- 排版能力：正文字号 14～28px 共七档（快捷键 `+` / `-`）、段落对齐（左/中/右）、行宽（宽/中/窄）。三者收在一枚紧凑的分段控件里：按钮高 20px、工具条 24px，桌面端占宽约 280px，把空间尽量留给正文。
- 工具栏可折叠：字号、对齐、行宽、主题、退出能整体收起，标题栏只留标题和一个「工具」按钮（快捷键 `t`）。收起与展开时标题栏高度完全不变（折叠开关与工具条等高），正文不会上下跳动；收起状态记在账号里，下次打开保持收起。
- 标题栏在各端都只有一行 33px：移动端把三个分组横排可滑，不换行、不因此变高。
- 对齐只作用于段落级元素，代码块、表格和 Mermaid 图保持原样；行高固定 1.85，行宽用 `em` 计算，字号调大时一行容纳的字数基本不变。
- 章节目录只对笔记生效：笔记含 H1～H4 标题时可在快捷栏打开，点击标题平滑定位并同步高亮；优化文本与原始转写没有标题可锚，读它们时目录入口整块不出现（不是置灰）。
- 浮层里不提供任何翻页入口：底部翻页栏、标题栏的「第几篇 / 共几篇」标记、`←` / `→` 快捷键都已在反馈后移除。文档级的上一篇/下一篇用阅读快捷栏；笔记之间的切换退出浮层后用笔记 Tab 栏。
- 阅读快捷栏常驻在所有任务详情页，阅读模式下会浮在浮层之上，可用它切换文档目录、笔记目录和上一篇/下一篇；浮层工具栏不再重复放"目录"按钮，目录入口只保留快捷栏那一处。
- 从文档集通过快捷栏切换文档时，阅读模式会延续到下一篇（面板重建后按原状态恢复）；新文档缺少正在读的那种内容时自动关闭浮层，不会停在一份空文档上。
- 字号、对齐、行宽按账号写入 `user_config` 跨设备跟随，并用 localStorage 缓存保证打开首帧就是上次的排版。

### 阅读历史

- 已完成文档成功展示后自动记录阅读历史；同一用户对同一任务只保留一条记录，再次阅读会更新上下文、阅读次数和最近阅读时间。
- 默认最多保留最近 100 个不同文档，超过上限后按最近阅读时间自动裁剪；上限可通过环境变量调整。
- 页眉“历史”入口支持鼠标悬浮和点击打开最近阅读浮层，数据会提前加载并在新增阅读后静默刷新，避免打开时因内容重排产生闪动。
- 点击浮层中的文档可恢复原文档集、条目和目录排序；点击“查看全部历史”进入独立历史页面。
- 完整历史按“今天 / 三天内 / 一周内 / 更久以前”分组，支持标题、文档描述、快捷时间段和自定义日期范围搜索。
- 阅读历史按账号隔离，支持游客账号；失去文档访问权限后不再返回对应记录。匿名访问公开文档时不创建服务端历史。
- 手机（竖屏与横屏）把主题、历史、反馈收进页眉「更多」按钮拉出的下行，额度电池与账号入口始终留在页眉上；历史浮层宽度自动限制在当前视口内。

### 文档全文搜索

- 页眉搜索统一进入 `/search` 独立页面，搜索结果以文档条目或未归档转写任务为单位，不再只返回文档集。
- 匿名用户可搜索公开、审核通过且未删除文档集中的内容；登录用户还可以搜索自己的私有/待审核文档以及未加入任何文档集的已完成转写。
- 管理员和 TOP 可搜索全部未删除文档与全部未归档已完成转写，并可只读打开其他账号的私有文档集；编辑、删除等写权限仍归内容所有者。
- 索引覆盖标题、描述、优化正文和原始正文，长正文按可配置长度分块并通过统一结果键去重返回。
- 结果展示所属文档集（如有）、创建者、内容来源、匹配字段和命中正文上下文；匹配词使用安全的文本片段渲染，不直接注入搜索引擎返回的 HTML。
- 搜索结果会再次通过 MySQL 校验实时访问权限，即使索引同步稍有延迟也不会返回已经撤回公开或删除的文档。
- 任务完成、加入/移出文档集、文档增删改、文档集公开/审核状态变化、正文重新优化以及智能标题重试都会同步更新索引；任务一旦归档便移除独立结果，移除最后一个文档条目后自动恢复。
- 搜索正常但没有结果时自动进入公开文档集；搜索服务故障时停留在结果页并提供重试，避免把服务异常误判成无结果。

## 系统结构

```text
浏览器（Vue 3 + Vite）
        │
        ├─ 本地分片上传 ─────────────┐
        ├─ OSS 直传 ── 阿里云 OSS ──┤
        └─ Bilibili URL ────────────┤
                                    ▼
                         FastAPI / SQLAlchemy
                                    │
              ┌─────────────┬───────┴────────┬──────────────┐
              ▼             ▼                ▼              ▼
       MySQL 业务数据    本地结果文件      Meilisearch   FFmpeg / yt-dlp
                                             全文索引          │
                                                               ▼
                                                   豆包 ASR / SenseVoice
                                                               │
                                                               ▼
                                                      LLM 优化、摘要与标题
```

### 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、Vite 6、Element Plus、Axios、md-editor-v3、DOMPurify |
| 后端 | FastAPI、Uvicorn、Pydantic、SQLAlchemy |
| 数据库 | MySQL 8.x |
| 全文搜索 | Meilisearch 1.x |
| 音视频 | FFmpeg、ffprobe、yt-dlp |
| ASR | 火山引擎豆包 ASR、本地 SenseVoice/FunASR |
| LLM | OpenAI 兼容接口，默认 DeepSeek |
| 存储 | 本地文件系统、阿里云 OSS（可选） |
| 认证 | bcrypt、HttpOnly Cookie、阿里云验证码/短信（可选） |

## 任务生命周期与并发模型

```text
UPLOADING → PENDING → QUEUED → PROCESSING → COMPLETED
     │          │         │          │
     └──────────┴─────────┴──────────┴────→ FAILED
```

| 状态 | 含义 |
| --- | --- |
| `UPLOADING` | 文件尚在上传或等待 OSS 完成确认 |
| `PENDING` | 上传已完成，等待调度 |
| `QUEUED` | 已进入并发队列，等待执行名额 |
| `PROCESSING` | 正在下载、提取音频、转写或生成结果 |
| `COMPLETED` | 已完成，可查看和导出结果 |
| `FAILED` | 处理失败或被用户取消 |

并发上限由 `Y2W_TASK_MAX_CONCURRENT` 控制，默认值为 `10`，合法范围为 `1`～`100`。排队任务会定期刷新心跳，支持在排队阶段取消；服务重启时无法恢复内存中的执行上下文，因此遗留的 `QUEUED` 任务会被启动清理标记为失败，用户可重新提交或重试。

任务执行被注册到 Uvicorn 主事件循环中的独立协程，不再占用请求生命周期。转写中的耗时外部调用不会长期持有请求数据库会话，并在关键阶段主动释放事务连接，避免批量提交任务时耗尽数据库连接池。

> 并发信号量是进程内的。生产环境当前按单 Uvicorn 进程设计；若改为多 worker，每个 worker 都会拥有自己的并发上限，需要同步调整配置或引入跨进程队列。

## 项目目录

```text
agent-y2w-py/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # FastAPI 入口与生命周期
│  │  ├─ config.py               # YAML、环境变量与配置模型
│  │  ├─ database.py             # 建库、建表和增量迁移
│  │  ├─ models/                 # SQLAlchemy 模型
│  │  ├─ routers/                # API 路由
│  │  ├─ services/               # 转写、认证、配额、文档等业务服务
│  │  └─ tasks/                  # 定时清理与失败告警
│  ├─ config.yaml
│  ├─ .env.example
│  └─ requirements.txt
├─ frontend/
│  ├─ src/
│  │  ├─ views/
│  │  ├─ components/
│  │  ├─ styles/                 # 设计令牌 tokens.css 与五套主题
│  │  └─ utils/
│  ├─ scripts/                   # 主题派生 gen-themes.mjs 与体检 audit-themes.mjs
│  └─ package.json
├─ release.ps1                   # 构建、冻结并重启生产环境
├─ restart-dev.ps1               # 重启开发前后端
├─ restart-prod.ps1              # 从冻结包重启生产环境
├─ stop-dev.ps1
└─ stop-prod.ps1
```

## 快速开始

### 1. 环境要求

- Python 3.10+
- Node.js 18+
- MySQL 8.x
- Meilisearch 1.x（文档标题、描述与正文全文搜索）
- FFmpeg（需同时提供 `ffmpeg` 与 `ffprobe`）
- 可用的豆包 ASR 或本地 SenseVoice 环境
- 可选：DeepSeek/OpenAI 兼容 LLM、阿里云 OSS、短信、验证码和 SMTP

### 2. 配置

```powershell
Copy-Item backend/.env.example backend/.env
```

至少检查以下项目：

- MySQL：`Y2W_DB_HOST`、`Y2W_DB_PORT`、`Y2W_DB_USERNAME`、`Y2W_DB_PASSWORD`、`Y2W_DB_DATABASE`
- 数据目录：`Y2W_STORAGE_BASE_PATH`
- 豆包 ASR：`Y2W_ASR_APP_ID`、`Y2W_ASR_ACCESS_TOKEN`
- 本地 ASR：`Y2W_SENSEVOICE_MODEL_PATH`、`Y2W_SENSEVOICE_DEVICE`
- LLM：`Y2W_LLM_DEEPSEEK_API_BASE`、`Y2W_LLM_DEEPSEEK_API_KEY`、`Y2W_LLM_DEEPSEEK_MODEL`
- FFmpeg：`Y2W_FFMPEG_PATH`
- 全文搜索：`Y2W_SEARCH_URL`、`Y2W_SEARCH_API_KEY`、`Y2W_SEARCH_INDEX_NAME`

敏感信息只应保存在 `backend/.env` 或系统环境变量中，不要提交真实密钥。

### 3. 安装依赖

```powershell
Set-Location backend
pip install -r requirements.txt

Set-Location ../frontend
npm install
```

本地 SenseVoice 还需要与运行设备匹配的 PyTorch、FunASR 和模型文件；仅使用豆包 ASR 时无需加载本地模型。

### 4. 启动开发环境

在项目根目录执行：

```powershell
.\restart-dev.ps1
```

| 服务 | 地址 |
| --- | --- |
| 前端开发服务器 | [http://localhost:3001](http://localhost:3001) |
| 后端 API | [http://localhost:8001](http://localhost:8001) |
| Meilisearch | [http://localhost:7700](http://localhost:7700) |
| Swagger | [http://localhost:8001/docs](http://localhost:8001/docs) |
| ReDoc | [http://localhost:8001/redoc](http://localhost:8001/redoc) |

开发环境由 Vite 将 `/api` 代理到 8001。后端未启用 `--reload`；修改 Python 代码后请再次运行 `restart-dev.ps1`，这可规避 Windows/Python 3.14 下子进程虚拟环境继承异常。

`restart-dev.ps1`、`restart-prod.ps1` 和 `release.ps1` 会尝试启动 WSL `Ubuntu-24.04` 中的 `meilisearch.service` 并检查 `7700` 健康状态。首次部署或需要修复索引时执行：

```powershell
Set-Location backend
python -m app.scripts.rebuild_document_search_index
```

也可以手动启动：

```powershell
Set-Location backend
$env:Y2W_SERVER_PORT=8001
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

```powershell
Set-Location frontend
$env:VITE_API_PORT=8001
$env:VITE_DEV_PORT=3001
npm run dev
```

## 配置体系

配置分为两层：

1. `backend/.env` 加载环境变量，已经存在的系统环境变量优先。
2. `backend/config.yaml` 负责结构化配置，并通过 Pydantic 校验。

YAML 支持两种占位符：

- `${ENV_VAR}`：读取环境变量。
- `${ENV_VAR:default}`：环境变量未设置时使用默认值。

常用配置如下，完整列表以 [`backend/.env.example`](backend/.env.example) 和 [`backend/config.yaml`](backend/config.yaml) 为准。

| 配置 | 默认/示例 | 说明 |
| --- | --- | --- |
| `Y2W_SERVER_PORT` | 开发 `8001`，生产 `3000` | 后端端口，也决定日志文件名和 Cookie 名 |
| `Y2W_STORAGE_BASE_PATH` | 自定义目录 | 上传、音频、结果和反馈附件的根目录 |
| `Y2W_SEARCH_URL` | `http://127.0.0.1:7700` | Meilisearch 服务地址 |
| `Y2W_SEARCH_WSL_DISTRO` | `Ubuntu-24.04` | 重启与发布脚本用于启动搜索服务的 WSL 发行版 |
| `Y2W_SEARCH_API_KEY` | 本地开发密钥 | Meilisearch 鉴权密钥，生产环境必须替换为随机强密钥 |
| `Y2W_SEARCH_INDEX_NAME` | `document_search_v1` | 文档全文搜索索引名称 |
| `Y2W_SEARCH_CHUNK_SIZE_CHARS` | `3000` | 单个正文索引块最大字符数 |
| `Y2W_SEARCH_CHUNK_OVERLAP_CHARS` | `200` | 相邻正文块重叠字符数 |
| `Y2W_TASK_MAX_CONCURRENT` | `10` | 单进程转写并发上限，范围 1～100 |
| `Y2W_UPLOAD_CHUNK_SIZE_MB` | `5` | 直连分片大小（MiB） |
| `Y2W_UPLOAD_CHUNK_MAX_RETRIES` | `3` | 单分片自动重试次数 |
| `Y2W_UPLOAD_STALE_TIMEOUT_SECONDS` | `300` | 上传无进展后的清理阈值（秒） |
| `Y2W_UPLOAD_DIRECT_BASE` | 空（关闭） | 直连上传基地址，如 `https://www.ai-y2w.com:8443`；留空即关闭直连加速 |
| `Y2W_UPLOAD_DIRECT_SIGNING_SECRET` | 空（关闭） | 直连上传 token 的 HMAC 签名密钥 |
| `Y2W_RATE_PER_MINUTE` | `3` | 单用户每分钟提交上限 |
| `Y2W_RATE_PER_HOUR` | `30` | 单用户每小时提交上限 |
| `Y2W_RATE_PER_DAY` | `60` | 单用户每日提交上限 |
| `Y2W_GUEST_DAILY_TASK_LIMIT` | `1` | 游客每日任务限制 |
| `Y2W_GUEST_MAX_DURATION_SECONDS` | `600` | 游客单任务最长时长 |
| `Y2W_QUOTA_DEFAULT_MONTHLY_LIMIT` | `18000` | 正式用户月度秒数 |
| `Y2W_QUOTA_GUEST_MONTHLY_LIMIT` | `3600` | 游客月度秒数 |
| `Y2W_OSS_ENABLED` | `false` | 是否启用 OSS 直传 |
| `Y2W_HISTORY_MAX_RECORDS` | `100` | 每个用户最多保留的不同阅读文档数 |
| `Y2W_HISTORY_PREVIEW_SIZE` | `8` | 页眉历史浮层展示数量 |

任务提交保留按分钟、小时和天的速率限制。此前重复的“60 秒高频任务异常检测”已从提交链路移除，避免与速率限制叠加造成误拦截；批量注册异常检测仍保留。

## 开发与生产端口

| 模式 | 前端 | 后端 | Cookie | 启动方式 |
| --- | --- | --- | --- | --- |
| 开发 | Vite `3001` | FastAPI `8001` | `y2w_token_8001` | `.\restart-dev.ps1` |
| 生产 | FastAPI 静态托管 `3000` | FastAPI `3000` | `y2w_token_3000` | `.\restart-prod.ps1` |

生产发布：

```powershell
.\release.ps1
```

该脚本构建前端、冻结后端发布包并重启 3000 端口生产服务。`restart-prod.ps1` 只重启已有冻结包，不会带上尚未发布的源码改动。

## 数据、文件与结果

### 数据库初始化

后端启动时会依次：

1. 创建不存在的数据库。
2. 根据 SQLAlchemy 模型创建表。
3. 执行缺失字段、枚举值和兼容数据的增量迁移。
4. 初始化 TOP 管理账号（配置存在且账号缺失时）。
5. 迁移历史任务与用户配置。

阅读历史表会随 SQLAlchemy 模型在首次启动新版后自动创建，无需手工执行建表脚本。

本次队列升级会自动把 `QUEUED` 加入任务状态枚举，无需手工改表。

### 文件目录

文件按日期存放在 `Y2W_STORAGE_BASE_PATH` 下：

```text
YYYY/MM/DD/
├─ uploads/              # 原始上传文件
├─ audio/                # FFmpeg 提取或切分的 WAV
└─ results/{task_id}/
   ├─ transcript.txt
   ├─ optimized.txt
   ├─ transcript.srt
   ├─ transcript.md
   └─ utterances.json
```

TXT 结果在下载接口中会转换为 DOCX；SRT、Markdown 和 JSON 保留原格式。删除任务时会同时清理关联本地文件，并按配置处理 OSS 对象。

## 账号、配额与安全

- 无账号访客可直接访问首页、共享文档库、公开文档详情，以及公开文档关联的转写正文、笔记和结果下载。
- 登录用户首次进入文集时，如果个人文档库为空，页面自动展示共享文档库；之后仍可主动进入“我的文档库”创建内容。
- 我的文档库、个人主页、审核、反馈、任务提交和所有写操作继续要求登录；页面会先询问是否前往登录，取消后可留在当前页面继续浏览。
- 登录、注册或游客登录成功后，会返回触发登录前的页面。退出账号后返回公开首页，而不是强制停留在登录页。
- 匿名访问私有文档或非公开任务时返回 `401` 并触发登录提示；已登录但无权限时返回 `403`。公开访问不会放宽创建、编辑、收藏、重试等写权限。
- 角色层级：`guest < user < admin < top`。
- 首次访问可自动创建游客账号；游客可升级为正式账号。
- 登录态使用端口隔离的 HttpOnly Cookie，默认 `SameSite=Lax`。
- 普通账号最多 8 个会话；TOP 账号仅允许本机登录且限制单会话。
- 正式用户与游客按月度时长配额计费；本地 y2w ASR 当前按 `0.1` 倍消耗。
- 任务提交使用独立的分钟、小时、日速率限制。
- 用户可取消上传中、待处理、排队中或处理中的任务，也可重试失败任务。
- API 对外返回统一的脱敏错误，完整异常只写入服务日志。

## 运维说明

### 日志

日志位于配置的数据目录中，按 `YYYY/MM/DD/app_{port}.log` 组织。开发与生产日志通过端口区分；默认单文件达到 10 MB 后轮转并保留 5 个备份。

### 定时任务

- 过期任务清理：处理长时间无心跳的上传、待处理、排队和处理中任务。
- 启动恢复：清理服务重启后无法继续的排队/处理中任务。
- 失败告警：扫描需要通知的系统异常任务并发送邮件；用户主动取消、配额或速率限制等业务失败不告警。

### 家庭宽带 IPv6 直连

开启直连上传加速（`Y2W_UPLOAD_DIRECT_BASE` 非空）后，需要维护三件事。运维脚本位于仓库根目录 `scripts/`（本地运维脚本，默认未纳入版本库）：

- `scripts/alidns_ddns.py`：检测本机稳定 IPv6 并更新阿里云 AAAA 记录；`ip` 子命令打印当前地址，`update` 幂等更新（地址一致时不写 DNS），AK 读取 `backend/.env` 的 `Y2W_DNS_ACCESS_KEY_ID` / `Y2W_DNS_ACCESS_KEY_SECRET`。
- `scripts/ddns-update.ps1`：定时任务包装器，输出写入 `D:\d-work\data\logs\y2w\ddns.log`，建议每 5 分钟执行一次。
- `scripts/sync-cert.ps1`：从云服务器 certbot 目录同步 TLS 证书到本地 nginx，仅在证书变化时 reload；建议每 12 小时执行一次。
- 云解析需配置 `www` 的 AAAA 记录（TTL 600，免费版最低值）指向家庭 IPv6，A 记录保留给 IPv4 回退。
- 直连 HTTPS 入口由本机 nginx 在 `8443` 端口提供（云服务器 80/443 端口被运营商封禁，无法直接给家宽使用）。

### API

主要 API 分组：

- `/api/tasks`：任务上传、URL 提交、查询、取消、重试和结果下载；发布在审核通过的公共文档库中的任务支持匿名只读访问。
- `/api/auth`：游客、登录、注册、短信、验证码和密码重置。
- `/api/user`：个人资料、默认 ASR、配额和用户管理。
- `/api/documents`：文档库、共享、收藏、排序和审核；共享列表、搜索、公开详情和公开文档列表为匿名只读接口。
- `/api/feedback`：反馈会话、关联任务、附件和未读状态。
- `/api/history`：记录、搜索和查询当前用户的文档阅读历史。
- `/api/asr/models`：前端可用的 ASR 模型列表。

接口参数与实时响应模型请直接查看开发环境的 Swagger `/docs`，避免维护一份容易过期的手工接口清单。

## 验证与开发约定

仓库当前没有配置自动化测试套件或统一 linter。提交前至少执行：

```powershell
python -m compileall backend/app

Set-Location frontend
npm run themes:audit          # 查令牌体漏、对比度、绕过令牌的写死色
npx vite build --outDir dist-check
```

> **不要在这里用 `npm run build`。** 它等同 `vite build`，输出目录就是 `frontend/dist/`，而 3000 端口的生产服务是直接读这个目录的静态文件 —— 本地跑一次等于就地发布，且产物不在版本控制里，无法用 git 回滚。要确认能构建就换输出目录，或走 `release.ps1`。

涉及主题改动时，`npm run themes:gen` 由暗夜基线重新派生其余四套主题（`npm run themes:dry` 只打印不落盘）。

涉及并发调度时，还应验证超过并发上限的批量任务、排队取消、服务重启清理和数据库连接池占用。

## 更新记录

详细版本说明见 [`更新公告.md`](更新公告.md)。

## License

[MIT](LICENSE)
