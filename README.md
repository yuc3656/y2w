# Y2W — 音视频转文字平台

Y2W 将本地音视频和 Bilibili 视频转为可搜索、可编辑的文字。用户可以查看逐句时间轴、生成优化稿、编写 Markdown 笔记，把多篇转写结果整理成文档集并连续阅读。后端使用 FastAPI，前端使用 Vue 3。

[在线体验](https://www.ai-y2w.com/landing.html) · [GitHub 源码](https://github.com/yuc3656/y2w) · [快速开始](#快速开始) · [运行回归测试](#验证与开发约定) · [Windows 自启动](#windows-生产环境自启动) · [发布与回滚](#生产发布与回滚) · [数据库迁移](#数据库初始化)

首次本地运行请使用独立的开发数据库、搜索索引和文件目录。应用启动时会检查并升级所连接的数据库，还会清理中断的任务。开发端口和生产端口分开，数据是否隔离取决于配置。

## 工作区与发布

独立仓库归档在 CreateHubs 的 hubs/202606/agent-y2w-py，以 2026 年 6 月 4 日首次提交为准。旧目录为 Windows 目录联接，服务、定时任务和虚拟环境仍会通过它访问本仓库。请保留联接。CreateHubs 中的静态入口仅含产品介绍页和公开素材，正式应用继续通过本仓库的发布脚本运行。

新文档库默认为私有。作者选择公开并保存后可直接访问，含文档的公开库会进入共享列表。历史上未公开成功的库迁移时保持私有。请留意一篇文档仍可通过其他公开库共享。

## 核心能力

- 本地上传：支持 `mp4`、`avi`、`mkv`、`mov`、`mp3`、`wav`、`flac`、`m4a`。
- 链接转写：使用 yt-dlp 提取 Bilibili 音频，并采用配置文件、Chrome、无 Cookie 的三级降级策略。
- 双 ASR 引擎：可选火山引擎豆包录音文件识别或本地 SenseVoice（界面名称为 y2w ASR）；Faster-Whisper 已预留实现，但默认不开放。
- 文本后处理：通过可配置的 OpenAI 兼容 LLM 接口进行标点修复、段落整理和智能标题生成。当前默认提供商为 DeepSeek。
- 大文件上传：支持服务端顺序分片上传、失败重试、落盘进度确认、上传取消；也支持浏览器直传阿里云 OSS。
- 结果管理：提供原始转写、优化文本、时间轴视图以及 DOCX、SRT、Markdown、JSON 导出；失败任务同样可以在列表点「查看」进入详情，看到状态、错误信息、来源与重试入口。
- 内容沉淀：支持任务 Markdown 笔记、个人/共享文档库、收藏、排序和可见性设置；公共文档库、公开转写正文与笔记允许无账号浏览。
- 连续阅读：从文档集进入任务后保留当前排序和文档位置，可通过悬浮快捷栏打开文档目录或切换上一篇/下一篇；文档目录支持按标题和简介搜索。
- 全屏阅读模式：笔记、优化文本、原始转写都能一键进入全屏无干扰阅读，支持正文字号、段落对齐（左/中/右）、行宽三档、主题切换与工具条收起；章节目录仅笔记具备，偏好写入账号配置、跨设备跟随。
- 阅读历史：自动记录登录用户最近阅读的文档，同一文档按最近阅读时间更新并最多保留 100 条；页眉可通过悬浮或点击快速查看，完整页面支持标题、描述和时间范围搜索。
- 全文搜索：统一检索公开文档、本人文档和本人未归档转写的标题、描述、优化正文与原始正文；管理员/TOP 可检索全部内容，结果展示命中高亮和正文上下文预览。
- 语义检索：在关键词之外增加向量通道，BM25 与向量在一次查询里加权融合，用一句话描述也能找到词面不同但意思相同的文档；向量服务不可用时自动退回纯关键词。
- 站内助手：页面右下角的悬浮对话窗，可以直接让助手提交转写链接、按语义找文档、查看自己的任务、诊断失败原因，或给出上传卡片；无关提问会柔性拒绝且不消耗工具调用。
- 外观主题：内置暗夜、石墨、阅读、护眼、亮白五套主题，默认「阅读」；选择写入账号配置、跨设备跟随，页眉与个人主页两处入口实时同步，首屏由内联脚本在样式表之前贴主题，不会闪白。
- 账号与运营：支持匿名访客以及游客、正式用户、管理员、TOP 四级账号角色；需要个人数据或写操作时才提示登录，并提供配额、速率限制、短信/验证码认证、反馈中心和失败告警。
- 并发队列：转写任务超过并发上限后进入“排队中”，默认同时执行 10 个任务，其余任务按信号量放行。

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
- 匿名用户可搜索公开且未删除文档集中的内容；登录用户还可以搜索自己的私有文档以及未加入任何文档集的已完成转写。
- 管理员和 TOP 可搜索全部未删除文档与全部未归档已完成转写，并可只读打开其他账号的私有文档集；编辑、删除等写权限仍归内容所有者。
- 索引覆盖标题、描述、优化正文和原始正文，长正文按可配置长度分块并通过统一结果键去重返回。
- 结果展示所属文档集（如有）、创建者、内容来源、匹配字段和命中正文上下文；匹配词使用安全的文本片段渲染，不直接注入搜索引擎返回的 HTML。
- 搜索结果会再次通过 MySQL 校验实时访问权限，即使索引同步稍有延迟也不会返回已经撤回公开或删除的文档。
- 任务完成、加入或移出文档集、文档增删改、文档集公开状态变化、正文重新优化以及智能标题重试都会触发后台索引更新。保存后，详情立即可读，搜索结果可能稍后更新。归档后移除独立结果，移除最后一个文档条目后自动恢复。
- 搜索正常但没有结果时自动进入公开文档集；搜索服务故障时停留在结果页并提供重试，避免把服务异常误判成无结果。

### 语义检索（BM25 + 向量混合）

- 索引同时写入正文分块与 2048 维向量；检索时 Meilisearch 在**同一次查询**里同时计算 BM25 与向量相似度，按 `Y2W_SEARCH_SEMANTIC_RATIO`（默认 `0.7`，`0` 即旧的纯关键词行为）加权融合后排序。
- 分块粒度 800 字 / 重叠 120：3000 字的向量会把多个话题平均掉，而且纯语义命中没有关键词可高亮，片段只能从块首裁剪，读起来常与提问无关。实测 1000 篇正文约 34,858 个分块、272 MB 向量。
- 向量由火山方舟 `doubao-embedding-vision-251215` 计算，按模型名、维度和正文的 SHA-1 缓存在 `doc_chunk_embedding` 表。增量更新按分块 ID 覆盖，标题变更可复用原正文的向量。所有批次确认成功后才删除多余的旧分块。
- 向量服务不可用（鉴权失败、超时、限流）时自动降级为纯关键词检索，接口不报错；写入向量失败的文档会显式 `_vectors.default = null` 退出语义通道，不会拖垮整批索引。
- 无正文的 metadata 兜底文档必须显式声明退出语义通道——配置了 embedder 之后，缺少 `_vectors` 的文档会让整批 200 条一起写入失败。
- 语义检索返回“最相关的前 50 条候选”（`Y2W_SEARCH_HYBRID_CANDIDATES`）而不是全库命中：向量近邻永远有 top-K，Meilisearch 的 `totalHits` 在混合模式下会退化成整个索引的规模。
- 换模型或换维度必须重建索引（`--recreate-index`）；`scripts/check_embedding.py` 是新模型的准入闸门，检查维度、确定性、相关与无关文本的区分度、以及向量空间各向异性。

### 站内助手

- 右下角悬浮球展开对话面板：桌面 380×560，移动端从底部抽屉展开（竖屏），横屏矮视口用 92vh 高度；进入全屏阅读时自动收起、退出恢复。面板层级低于全屏阅读浮层，高于页眉与阅读快捷栏。
- 能力边界明确，只做四类事：提交 B 站链接转写、给出上传卡片、按语义查找用户可见的文档、诊断任务失败或长时间无响应。写代码、翻译、闲聊等无关请求会一句话柔性拒绝，**且不产生任何工具调用**（实测一次拒答约 1.1k token）。
- 工具：`search_documents`、`submit_url_task`、`list_my_tasks`、`diagnose_task`、`request_file_upload`。工具一律调用既有服务函数，权限过滤只有一处实现，助手无法绕过。
- 权限门写死在工具内部而不是提示词里：`diagnose_task` 先做归属校验，普通用户只能查自己的任务；日志由服务端按日期目录枚举、逐行只保留含该任务编号的行，并按行数与字节数截断，模型没有任何“扩大访问范围”的工具面。
- 任务诊断会结合数据库字段、停滞判定（阈值与清理任务对齐）和日志摘要给出原因归类；信息不足时如实说明不足，不编造。
- 事件协议为 `meta / text / tool_call / tool_result / card / usage / error / done`，前端用 `fetch + ReadableStream` 逐块解析（axios 拿不到裸流），正文按增量用 `requestAnimationFrame` 合并渲染。
- 提交任务时**跟随用户在首页/个人设置里选的 ASR 引擎**（`sys_user.default_asr_model`），用户没特别要求就不覆盖；工具摘要里会说明实际使用的引擎。
- LLM 凭证可与转写优化分开：`agent.api_base` / `agent.api_key` 填了就走独立 Key，方便在服务商后台单独查看助手的 token 消耗。
- 上传卡片复用首页同一套上传内核（`composables/useTaskUpload.js`），避免两处逻辑漂移。
- 三档配额：游客 / 正式用户 / 管理员+TOP，覆盖每日对话条数、每分钟请求、输入长度、工具轮次、工具结果字符数、携带历史轮数和每日 token 预算；token 超出软上限时只降级（历史轮数减半、工具轮次收紧），不硬失败。
- 助手正文只渲染 Markdown 子集（段落、列表、加粗、行内代码；先整体转义再套格式，无注入面）——完整渲染器会把 md-editor-v3 + mermaid 约 850 KB 拖进主包。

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
     （含向量缓存表）                    （分块 + 向量索引）      │
                                                               ▼
                                                   豆包 ASR / SenseVoice
                                                               │
                                                               ▼
                                                      LLM 优化、摘要与标题
                                                               │
                                                               ▼
                                          站内助手（工具调用 → 任务 / 文档 / 日志）
```

### 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、Vite 6、Element Plus、Axios、md-editor-v3、DOMPurify |
| 前端验证 | Playwright 覆盖账号切换、轮询、桌面与移动布局、笔记、助手及上传 |
| 后端 | FastAPI、Uvicorn、Pydantic、SQLAlchemy |
| 数据库 | MySQL 8.x |
| 全文搜索 | Meilisearch 1.x（BM25 + 向量混合检索） |
| 向量化 | 火山方舟 doubao-embedding（2048 维，可切本地实现） |
| 助手引擎 | pydantic-ai（OpenAI 兼容 provider，仅引擎层依赖） |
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

每个任务从第 1 轮开始。网页和助手重试时，只有仍处于失败状态的原轮次能领取下一轮。调度、心跳、保存结果和超时清理都核对任务编号、轮次和状态。后台协程只在读写数据库时开启短会话。已经发出的远程请求可能继续运行，迟到的返回值会被丢弃。

> 并发信号量是进程内的。生产环境当前按单 Uvicorn 进程设计；若改为多 worker，每个 worker 都会拥有自己的并发上限，需要同步调整配置或引入跨进程队列。

## 项目目录

```text
agent-y2w-py/
├─ backend/
│  ├─ app/
│  │  ├─ main.py                 # FastAPI 入口与生命周期
│  │  ├─ config.py               # YAML、环境变量与配置模型
│  │  ├─ database.py             # 数据库连接、初始化与会话管理
│  │  ├─ migrations/             # MySQL 版本化迁移、结构校验和迁移锁
│  │  ├─ release_checks.py       # 存储与数据库就绪检查、上一版静态资源兼容
│  │  ├─ scripts/               # 迁移核对、索引维护和性能测量
│  │  ├─ models/                 # SQLAlchemy 模型
│  │  ├─ routers/                # API 路由
│  │  ├─ services/               # 转写、认证、配额、文档、向量化、站内助手等业务服务
│  │  │  └─ agent/               # 助手引擎、工具注册表与权限门、配额、提示词
│  │  └─ tasks/                  # 定时清理与失败告警
│  ├─ tests/                    # 单元测试、MySQL 集成测试和离线浏览器环境
│  ├─ config.yaml
│  ├─ .env.example
│  └─ requirements.txt
├─ frontend/
│  ├─ src/
│  │  ├─ views/
│  │  ├─ components/
│  │  ├─ styles/                 # 设计令牌 tokens.css 与五套主题
│  │  ├─ composables/            # 上传、账号状态、任务列表和优化轮询
│  │  ├─ ui.js                   # Element Plus 组件注册及样式
│  │  └─ utils/
│  ├─ scripts/                   # 主题派生 / 体检，以及 Playwright 验证与诊断脚本
│  └─ package.json
├─ scripts/                      # Windows 服务启动、资源打包和隔离测试
├─ verify.ps1                    # 一键回归，可选独立 MySQL
├─ check-prod.ps1                # 只读检查生产服务及访问链路
├─ release.ps1                   # 构建、冻结并重启生产环境
├─ restart-dev.ps1               # 重启开发前后端
├─ restart-prod.ps1              # 从冻结包重启生产环境
├─ stop-dev.ps1
└─ stop-prod.ps1
```

## 快速开始

下列命令使用 Windows PowerShell，默认从仓库根目录执行。

### 1. 环境要求

- Python 3.10+
- Node.js 18+
- MySQL 8.x
- Meilisearch 1.x（文档标题、描述与正文全文搜索）
- FFmpeg（需同时提供 `ffmpeg` 与 `ffprobe`）
- 可用的豆包 ASR 或本地 SenseVoice 环境
- 可选：火山方舟向量化服务（语义检索）、OpenAI 兼容 LLM（站内助手）
- 可选：DeepSeek/OpenAI 兼容 LLM、阿里云 OSS、短信、验证码和 SMTP

### 2. 配置

```powershell
if (!(Test-Path -LiteralPath .\backend\.env)) {
    Copy-Item -LiteralPath .\backend\.env.example -Destination .\backend\.env
}
```

至少检查以下项目：

- MySQL：`Y2W_DB_HOST`、`Y2W_DB_PORT`、`Y2W_DB_USERNAME`、`Y2W_DB_PASSWORD`、`Y2W_DB_DATABASE`
- 数据目录：`Y2W_STORAGE_BASE_PATH`
- 豆包 ASR：`Y2W_ASR_APP_ID`、`Y2W_ASR_ACCESS_TOKEN`
- 本地 ASR：`Y2W_SENSEVOICE_MODEL_PATH`、`Y2W_SENSEVOICE_DEVICE`
- LLM：`Y2W_LLM_DEEPSEEK_API_BASE`、`Y2W_LLM_DEEPSEEK_API_KEY`、`Y2W_LLM_DEEPSEEK_MODEL`
- FFmpeg：`Y2W_FFMPEG_PATH`
- 全文搜索：`Y2W_SEARCH_URL`、`Y2W_SEARCH_API_KEY`、`Y2W_SEARCH_INDEX_NAME`
- 语义检索：`Y2W_EMBEDDING_ENABLED`、`Y2W_EMBEDDING_MODEL`、`Y2W_EMBEDDING_API_KEY`、`Y2W_EMBEDDING_DIMENSIONS`
- 站内助手：`Y2W_AGENT_ENABLED`、`Y2W_AGENT_PROVIDER`、`Y2W_AGENT_MODEL`、`Y2W_AGENT_API_KEY`（可选，独立计费）

敏感信息只应保存在 `backend/.env` 或系统环境变量中，不要提交真实密钥。首次初始化 TOP 账号前请设置 `Y2W_TOP_USERNAME` 和 `Y2W_TOP_PASSWORD`。启用鉴权搜索时请显式设置 `Y2W_SEARCH_API_KEY`。参见[凭据管理与提交检查](SECURITY.md)。

### 3. 安装依赖

项目脚本使用仓库根目录的 `.venv`。首次安装时执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
Push-Location frontend
npm ci
Pop-Location
```

应用启动后会在后台尝试预加载 SenseVoice。需要本地识别时，请安装与运行设备匹配的 PyTorch、FunASR 并配置模型路径。健康接口返回成功时，模型可能仍在加载。

### 4. 启动开发环境

在新机器上，先启动并配置 MySQL 和 Meilisearch，再从仓库根目录打开两个 PowerShell 窗口，分别运行后端和前端。

```powershell
Set-Location backend
$env:Y2W_SERVER_PORT=8001
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

```powershell
Set-Location frontend
$env:VITE_API_PORT=8001
$env:VITE_DEV_PORT=3001
npm run dev
```

已按下节配置原生服务的 Windows 主机，也可以用 `.\restart-dev.ps1` 检查依赖并重启开发前后端。该脚本会先运行 `native-services.ps1`，依赖本机特定的服务路径和数据目录。

| 服务 | 地址 |
| --- | --- |
| 前端开发服务器 | [http://localhost:3001](http://localhost:3001) |
| 后端 API | [http://localhost:8001](http://localhost:8001) |
| Meilisearch | [http://localhost:7700](http://localhost:7700) |
| Swagger | [http://localhost:8001/docs](http://localhost:8001/docs) |
| ReDoc | [http://localhost:8001/redoc](http://localhost:8001/redoc) |

开发环境由 Vite 将 `/api` 代理到 8001。后端未启用 `--reload`；修改 Python 代码后请再次运行 `restart-dev.ps1`，这可规避 Windows/Python 3.14 下子进程虚拟环境继承异常。

## Windows 生产环境自启动

以下是现有生产主机的部署方式。Windows 服务管理器在开机时启动以下五项服务，无需登录或启动 WSL。仓库中的发布脚本复用已注册的服务，首次部署需要单独准备服务、目录及权限。服务以 LocalService 身份运行，使用各自的服务 SID 访问资源。故障重启延迟依次为 10 秒、30 秒、60 秒，故障计数在 24 小时无故障后重置。

| 服务名 | 职责 |
| --- | --- |
| `MySQLY2W` | MySQL 8.0.46，监听 `127.0.0.1:3306` |
| `Y2WMeili` | Meilisearch 1.50.0，监听 `127.0.0.1:7700` |
| `Y2WApp` | 执行 `scripts/service_app.py`，读取 `release/current.txt` 并等待数据库和搜索就绪，从冻结包启动 3000 端口的应用 |
| `Y2WNginx` | 使用原 Nginx 配置监听 80 端口，同时代理 3000 和另一个 5000 端口站点 |
| `Y2WFrpc` | 使用原 FRPC 隧道转发到 Nginx，`loginFailExit = false`，开机网络未就绪时继续尝试连接 |

- 在仓库根目录运行 `.\check-prod.ps1 -PublicOrigin https://www.ai-y2w.com`。它检查服务、监听进程、冻结包版本、数据库、搜索、FRPC 连接和三层 HTTP 访问。省略参数可跳过公网检查。
- 需要重启应用时用 `.\restart-prod.ps1`，只停止应用时用 `.\stop-prod.ps1`。发布仍用 `.\release.ps1`。服务启动器在发布期间短暂读取 `release/service-request.txt`，过期 180 秒后忽略。只有健康检查和版本核对均通过才更新长期启动指针。旧登录启动项已移出启动目录。旧批处理入口在受服务管理的主机上只做检查。
- WinSW 配置和滚动日志位于 `D:\d-work\database\windows-services\boot`。本机模型副本在其中的 `cache\models`，原始文件和结果仍位于 `D:\d-work\data`。更换 Python 或 FFmpeg 路径时，需要核对服务账户的读取和执行权限。不要恢复旧的登录启动项或同时启动旧脚本的用户级进程。

- 用 `Get-Service MySQLY2W,Y2WMeili` 查看服务状态。发现已注册的服务后，`native-services.ps1` 等待其就绪，核对监听进程和服务的关系，不再启动用户级副本。若服务被手动停用，需先由管理员恢复服务。没有注册这两项依赖服务的旧环境仍可使用原启动方式。
- `D:\d-work\database\windows-services` 下的 WinSW 配置含搜索密钥，保留目录访问限制。轮换密钥时也要更新服务配置与应用配置。不要将此目录提交到版本库。
- `D:\d-work\services` 保存原生程序。`D:\d-work\database` 下的 `my.ini`、`mysql`、`meilisearch\data.ms` 是生产配置与存储。启动器只接管已恢复的实例，缺少数据或端口归属异常时停止启动。先恢复数据库与搜索 dump，再启动应用。
- `.\native-services.ps1 -CheckOnly` 验证监听进程、数据库目录及索引访问。要用当前生产配置检查，追加 `-Backend ".\release\packages\$((Get-Content release\current.txt -Raw).Trim())\backend"`。生产从冻结包的配置加载连接参数。
- 开发和生产不要同时对同一个数据库运行索引消费者。迁移时先停写，再校验数据库备份及搜索 dump。切换后旧库不再更新。回退数据库前先备份 Windows 端并同步切换后的增量，避免丢失新数据。

首次部署或需要修复索引时，先确认增量消费者已经停止，再执行以下命令。

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m app.scripts.rebuild_document_search_index
Pop-Location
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
| `Y2W_ARCHIVE_ENABLED` | `false` | 仅在生产发布包中启用内置定时归档 |
| `Y2W_ARCHIVE_ROOT` | 空 | 独立归档目录的绝对路径，例如 `E:\move-u-work\y2w` |
| `Y2W_ARCHIVE_DISK_ID` | 空 | 首次初始化生成的移动盘标识，须与归档目录内的 `.archive-id` 一致 |
| `Y2W_ARCHIVE_HOUR` | `4` | 本地时间 0～23 点整，错过当次不补跑 |
| `Y2W_ARCHIVE_KEEP_DAYS` | `7` | 任务最后更新时间和每份媒体的修改时间都须超过此天数 |
| `Y2W_ARCHIVE_RESERVE_MB` | `1024` | 归档盘最少保留的可用空间（MiB） |
| `Y2W_SEARCH_URL` | `http://127.0.0.1:7700` | Meilisearch 服务地址 |
| `Y2W_SEARCH_API_KEY` | 本地开发密钥 | Meilisearch 鉴权密钥，生产环境必须替换为随机强密钥 |
| `Y2W_SEARCH_INDEX_NAME` | `document_search_v1` | 文档全文搜索索引名称 |
| `Y2W_SEARCH_INDEX_POLL_SECONDS` | `1` | 队列空闲时等待的秒数 |
| `Y2W_SEARCH_INDEX_RETRY_MAX_SECONDS` | `300` | 索引失败后指数退避的最长秒数 |
| `Y2W_SEARCH_CHUNK_SIZE_CHARS` | `800` | 单个正文索引块最大字符数（语义检索需与向量窗口匹配） |
| `Y2W_SEARCH_CHUNK_OVERLAP_CHARS` | `120` | 相邻正文块重叠字符数 |
| `Y2W_SEARCH_HYBRID_ENABLED` | `false` | 是否启用语义通道（关键词通道始终可用） |
| `Y2W_SEARCH_SEMANTIC_RATIO` | `0.7` | 语义权重，`0` 即纯关键词 |
| `Y2W_SEARCH_HYBRID_CANDIDATES` | `50` | 语义模式下返回的候选上限 |
| `Y2W_EMBEDDING_ENABLED` | `false` | 是否写入/使用向量；与 hybrid 开关独立，便于先灌向量再开检索 |
| `Y2W_EMBEDDING_MODEL` | `doubao-embedding-vision-251215` | 向量化模型 |
| `Y2W_EMBEDDING_DIMENSIONS` | `2048` | 向量维度，必须与模型实测一致 |
| `Y2W_EMBEDDING_CONCURRENCY` | `24` | 单条端点并发数（越大越快，注意服务端限流） |
| `Y2W_AGENT_ENABLED` | `false` | 是否开启站内助手 |
| `Y2W_AGENT_PROVIDER` | `deepseek` | 助手使用的 LLM provider，复用 `llm.providers` 配置 |
| `Y2W_AGENT_API_BASE` | `https://api.deepseek.com/v1` | 助手的独立 API 地址，留空回落到 provider 配置 |
| `Y2W_AGENT_API_KEY` | 空 | 助手的独立 Key；填了就不走 `llm.providers`，可在服务商后台单独查看助手的 token 消耗 |
| `Y2W_TASK_MAX_CONCURRENT` | `10` | 单进程转写并发上限，范围 1～100 |
| `Y2W_UPLOAD_CHUNK_SIZE_MB` | `5` | 分片大小（MiB） |
| `Y2W_UPLOAD_CHUNK_MAX_RETRIES` | `3` | 单分片自动重试次数 |
| `Y2W_UPLOAD_STALE_TIMEOUT_SECONDS` | `300` | 上传无进展后的清理阈值（秒） |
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

### 首页 OSS 分片直传与续传

与同机 CreateHubs 共用 OSS 和 CDN 月预算，默认 30 元。管理员可在 CreateHubs 的「管理看板」调整限额，设为 0 会暂停两站的新云传输。CreateHubs 的资源分发开关仅影响展厅，Y2W 的文件直传不经过展厅 CDN。

两站应使用同一计费账号，先部署带账单权限的 CreateHubs，再更新 Y2W 的前后端。Y2W 无需账单凭据。生产端口 3000 通过回环地址访问 CreateHubs 5000 的 `POST /internal/cloud-budget`，开发端口 8001 对应 5001。其他端口、预算服务不可用、账单不可用或额度不足时走本地。按北京时间跨月后重新查账，原有的个人加速偏好会保留。

新任务及文档封面会在申请签名时检查预算。直传期间若后续分片、续传或确认环节触发保护，当前页面使用原文件在同一任务从头本地上传。已进入队列但尚未从 OSS 取回的文件可能需要重传。已签发的直传地址在到期前仍可能产生费用，预算保护无法保证最终扣款封顶。

勾选「云端直传加速」后，已配置 OSS 的服务对超过一个分片的文件启用浏览器并发直传。默认每片 5 MiB，沿用上表分片大小和重试次数。小文件和旧客户端沿用单次 PUT。未启用 OSS 时仍走本地上传。使用原 OSS 接入域名，不自动开启收费的全球传输加速。

- 同一页面最多同时上传 4 个分片，慢速网络从 1 路起步，其他网络从 3 路起步。遇到错误降低并发，连续成功后逐步恢复。任务行显示近期传输速率与预计剩余时间，合并期间显示确认状态。
- 如果刷新页面或重试耗尽，在原账号的任务列表点「续传」，重新选择同名、同大小的原文件。浏览器逐片核对 OSS 已收到的分片，只补传缺失部分。无需重新建任务或重新选择模型。上传无进展达到清理阈值（默认 300 秒）后可能失效，点「取消」或删除也会终止分片会话。
- 上线前确认 RAM 身份具备上传前缀内的读写、删除、`oss:ListParts` 和 `oss:AbortMultipartUpload` 权限。浏览器需要允许来自本站的 PUT 和 Content-Type 请求头，服务端通过 [ListParts](https://help.aliyun.com/zh/oss/developer-reference/listparts) 核对分片，不依赖前端读取 ETag。建议在 OSS 设置清理未完成分片的生命周期，作为中止请求失败时的补充。
- 发布前备份数据库并确认前后端一起升级。迁移 `004_oss_upload` 在转写任务表新增两个可空字段，保存 OSS 会话和分片大小。升级后旧程序的迁移检查可能拒绝较新的版本，回滚需使用兼容版本或配套备份。不要把签名地址、会话标识和凭据写入诊断记录。

## 开发与生产端口

| 模式 | 前端 | 后端 | Cookie | 启动方式 |
| --- | --- | --- | --- | --- |
| 开发 | Vite `3001` | FastAPI `8001` | `y2w_token_8001` | `.\restart-dev.ps1` |
| 生产 | FastAPI 静态托管 `3000` | FastAPI `3000` | `y2w_token_3000` | `.\restart-prod.ps1` |

## 历史音视频归档与恢复

生产发布包由 Y2W 内置调度器按本地时间每天触发一次。服务停机、电脑休眠错过执行分钟时不补跑，也不唤醒电脑。移动盘缺失或标识不符会记日志并跳过当天，下一次会扫描所有积压任务。开发服务不执行定时归档。

仅处理已完成任务的原始上传、下载文件、提取音频和可明确归属的旧版音频切片。失败任务保留原文件供重试。转写结果、笔记和封面仍在原处。归档后删除站内任务不会删除移动盘副本，处理用户数据删除请求时需单独考虑归档。**本地清理后，移动盘可能是媒体的唯一副本。**

首次使用时在 `backend/.env` 设置 `Y2W_ARCHIVE_ROOT`，要求上级目录存在，目标目录为空或不存在。仅在绑定新盘时执行一次 `--init`，将输出的 `Y2W_ARCHIVE_DISK_ID` 填回配置。已绑定的盘只改盘符时保留原标识。先预览再试跑，设置 `Y2W_ARCHIVE_ENABLED=true` 并重新发布后自动执行。手动命令与定时执行共用本地互斥锁，手动操作不受开关限制。

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m app.scripts.archive_media --init
# 写入上一步输出的标识后执行
..\.venv\Scripts\python.exe -m app.scripts.archive_media --dry-run
..\.venv\Scripts\python.exe -m app.scripts.archive_media --execute --limit 3
..\.venv\Scripts\python.exe -m app.scripts.archive_media --execute
..\.venv\Scripts\python.exe -m app.scripts.archive_media --restore <task_id>
```

预览只统计源文件，不试写。执行时逐任务复制到归档盘的 `.staging`，刷盘并回读校验字节数和 SHA-256，再按原相对路径发布。已有文件内容不同会保留两边并记录冲突。整组通过校验后写入 `manifests/<task_id>.json` 和本机 `{Y2W_STORAGE_BASE_PATH}/.media-archive/index.sqlite3` 的 `task_media_archive` 表，再检查任务状态和文件是否变化，逐文件清理本地副本。中断时保留已发布的归档，下次自动复核并继续。运行统计见生产日志中的「媒体归档」。

请保留本机索引。恢复命令依赖本机索引及对应移动盘，只恢复媒体，不重建已删除的业务记录，不覆盖内容不同的文件。恢复中断后可重跑同一命令。新恢复的文件按本机修改时间重新计算保留期。旧版含冒号的 NTFS 备用数据流在归档盘上保存为普通文件，清单的 `archive_path` 记录实际位置，恢复时写回原数据流。

## 生产发布与回滚

### 准备发布

1. 运行[完整回归](#验证与开发约定)，确认结果通过。记录 `release/current.txt` 中的版本号，保留对应冻结包。
2. 备份 MySQL、业务文件和搜索数据。在隔离实例恢复数据库，核对表结构、行数及内容校验值，再演练迁移。发布脚本不会自动备份数据。
3. 只构建候选包，核对输出的版本号、配置和静态资源。脚本把前端产物、后端源码、配置和 `.env` 复制到 `release/packages/<版本号>/`。运行时仍复用根目录的 `.venv`，因此升级依赖前也要确认上一版能在该环境中运行。

```powershell
Get-Content .\release\current.txt
.\release.ps1 -PrepareOnly
```

### 切换与验收

暂停新提交，等上传、排队、转写和文本重新生成完成。脚本会拦截仍在处理的转写任务。使用上一步生成的版本号执行切换，随后检查本机应用、Nginx 代理和公网入口。

```powershell
$version = Read-Host '输入已核对的候选包版本号'
.\restart-prod.ps1 -Version $version
.\check-prod.ps1 -PublicOrigin https://www.ai-y2w.com
```

只运行 `.\restart-prod.ps1` 会重启当前冻结包。直接运行 `.\release.ps1` 会连续执行打包和切换。仅验证构建时请用 `.\verify.ps1`。

| 检查项 | 成功条件 |
| --- | --- |
| `GET /api/health` | 应用进程响应，返回 `running` |
| `GET /api/ready` | 必要业务目录可访问，任务表和搜索队列表可查询，返回 `ready`。检查失败时返回 HTTP 503 |
| `.\check-prod.ps1` | 五项服务运行且为自动启动，监听进程与冻结包匹配，数据库、索引、FRPC 连接、健康及共享文档库查询通过。传入 `-PublicOrigin` 后还会检查公网 |
| 数据和页面 | 比对业务表结构、行数、内容及迁移记录。逐项解释切换期间的新写入，例如会话活跃时间。用浏览器打开首页和已有文档，确认正文、笔记和静态资源可用 |

### 发布检查和失败恢复

- 切换前核对当前包、数据库和搜索服务，检查在途任务。切换及恢复共用独占文件锁，第二个发布进程不能同时改动版本指针。预检不通过时保留原服务。
- 检查进程归属、`/api/health` 和共享文档库查询。支持就绪检查的新包还要通过 `/api/ready` 和首页文件逐字节比对。存活接口保留原响应。新接口检查必要业务目录和数据库表，故障时返回 503。启动时会在各业务目录试写临时文件。
- Windows 的 `Y2WApp` 切换到不同版本时，如新包未通过检查，脚本会尝试重新启动并验证上一次健康包。即使恢复成功，原发布仍返回失败。初次安装、原版本重启和未注册服务的手动进程不自动切换版本。检查失败时查看实际监听进程和日志，再运行 `.\check-prod.ps1 -PublicOrigin https://www.ai-y2w.com`。
- `release/current.txt` 只在验证成功后更新。回滚仅恢复应用版本，数据库和用户文件保持现状。手动恢复使用 `.\restart-prod.ps1 -Version <上一个可用版本>`。遇到不兼容的结构变化须单独评估数据恢复，勿自动覆盖用户新增数据。
- 新包只保留上一版中当前构建缺少的带哈希资源，让发布前已打开的标签页仍能加载详情和编辑器。应用为入口 HTML 设置 `no-cache`，带哈希资源可长期缓存。公网代理可能覆盖响应头。排查旧页面加载失败时，分别核对 3000 端口、本机 Nginx 和公网的缓存策略与资源文件名。

## 数据、文件与结果

### 数据库初始化

启动时确认数据库存在，在同一条 MySQL 连接上获取当前库的迁移锁，按 `backend/app/migrations/` 中的版本顺序执行。完成结构校验后才初始化 TOP 账号和分配历史无主任务。

| 版本 | 负责范围 |
| --- | --- |
| `001_legacy` | 建立业务表，兼容旧字段、任务枚举、收藏、笔记和旧 ASR 偏好 |
| `002_execution` | 任务轮次、配额预占与 InnoDB 校验 |
| `003_search` | 索引队列表、复合主键与事务引擎 |

已有第四阶段结构的库首次升级会新增 `y2w_schema_migration` 记录表，逐步校验后登记版本。后续启动跳过已登记步骤的升级操作，仍检查结构。发现未知版本、记录不连续或结构不兼容会停止启动。

从仓库根目录执行以下命令，可在只读事务中核对当前配置所指数据库的结构及迁移记录。输出“结构兼容，尚未登记”表示该步校验已通过，记录会在新版应用正常启动时写入。检查前请核对 `Y2W_CONFIG` 和数据库相关环境变量，避免把开发库结果当作生产库结果。

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m app.scripts.check_migrations
Pop-Location
```

MySQL 的 DDL 会隐式提交。每个升级步骤必须可中断重跑，验证通过后再登记。新增结构需添加下一个版本的 `upgrade`、`validate` 并注册到 `STEPS`，同时补空库、旧库和重放验证。发布前备份业务库与文件，确保旧包兼容保留的结构。

### 任务轮次与月度配额升级

1. 先停止新提交，等上传、排队和处理中任务结束，再停止共用数据库的旧进程。备份数据库及文件目录。请勿让开发环境和生产环境的新旧进程同时写同一库。
2. 单实例启动时，`002_execution` 为旧表追加 `transcribe_task.attempt_no INT NOT NULL DEFAULT 1`，并创建 `task_quota`。流水主键是任务编号和轮次。本次迁移不回填历史账单，不重算已用额度，也不搬动原文件。任务、用户、月额度及流水表都要使用 InnoDB。MySQL DDL 会隐式提交，建议在维护窗口内升级。结构检查失败时启动中止，核对后可以重跑。
3. 核对升级前后的任务数量、各状态数量、历史结果下载和当月用量。进行一次小文件转写，核对完成任务的结果路径和对应的 `settled` 流水。确认取消或失败任务的预占已释放后恢复流量。
4. 回退应用前同样先停止提交并等任务结束。以下查询应返回空集。若仍有预占，先用新版核查对应任务及超时回收情况。旧版可保留新增列和流水表，回退无需删表或恢复旧备份。

```sql
SELECT task_id, attempt_no, user_no, period, seconds
FROM task_quota WHERE state = 'reserved';
```

### 后台索引队列升级

第三阶段仅追加 InnoDB 表 `search_job`，启动时自动创建并核对列名和复合主键。它记录待更新的任务或文档库编号、版本、失败次数与调度时间。升级保留历史数据、原文件路径和现有搜索索引，无需全量重建。

沿用单进程部署。请确保同一库只有一个索引消费者，避免与全量重建并行。业务变更与入队同事务提交，正文重新优化使用同目录临时文件逐个替换。后台按最新数据重建，重复入队会合并。旧版本的成功或失败回执都不会移除更新版本。进程中断后未确认的记录会重新处理。文件系统和 MySQL 无法跨系统原子提交，异常断电后应核对正在重新优化的任务。

可在 MySQL 中查看待处理量、最早入队时间和重试次数。日志中的 `wait_ms` 包含重试等待，`run_ms` 是本次处理用时。

```sql
SELECT kind, COUNT(*) AS pending, MIN(created_at) AS oldest,
       MAX(failures) AS max_failures, MIN(ready_at) AS next_attempt
FROM search_job GROUP BY kind;
```

积压时先检查搜索服务可用性和索引错误日志。恢复后后台会重试。回退前请停止新写入，等上面查询返回空集，再停止新版进程，保留新增表。关闭全文搜索期间不会新增或消费索引任务，重新启用时需要核对这段时间的变更，必要时重建索引。

### 第三阶段性能对比

2026-12-14 在同一台 Windows 开发机上，分别用第二阶段和第三阶段代码运行隔离的 FastAPI 应用。每个场景 5 批，每批 4 个并发请求，数据库使用临时 SQLite。搜索调用、读取原文、向索引提交一批分块分别引入 100 ms 的同步等待。延迟由每 10 ms 唤醒一次的协程测量，取每批最大额外等待的中位数。请求 P95 取 20 次请求中的第 19 个顺序统计量。

| 场景 | 事件循环延迟，优化前 → 优化后 | 请求 P95，优化前 → 优化后 |
| --- | ---: | ---: |
| 搜索 | 400.4 → 15.3 ms | 412.5 → 113.2 ms |
| 任务详情读取 | 412.5 → 14.9 ms | 431.8 → 131.0 ms |
| 编辑文档 | 421.3 → 14.3 ms | 442.2 → 95.5 ms |

编辑场景反复写入同一组 4 个条目。为分开测量接口和后台处理，基准在 20 个请求完成后才开始消费队列。索引提交由 20 次合并为 4 次，后台另外耗时 462.1 ms，队列清空。实际服务持续消费，合并次数随请求间隔变化。该实验只衡量受控等待对接口和事件循环的影响，线上结果还受模型、磁盘、网络及并发量影响。

另用隔离 MySQL 8.0.46 和 Meilisearch 1.50.0 验证了恢复流程。在索引已写入、数据库尚未确认时退出消费者进程，新进程重放后仍为 1 条搜索文档、1 次结算。删除任务后搜索文档为 0，原结算保留。

### 文件目录

文件按日期存放在 `Y2W_STORAGE_BASE_PATH` 下：

```text
├─ uploads/YYYY/MM/DD/{task_id}/                   # 原始输入，下载内容按轮次隔离
├─ audio/YYYY/MM/DD/{task_id}/attempt-{n}/         # 通过时长校验的 WAV
└─ results/YYYY/MM/DD/{task_id}/attempt-{n}/
   ├─ transcript.txt
   ├─ optimized.txt
   ├─ transcript.srt
   ├─ transcript.md
   └─ utterances.json
```

下载沿用数据库记录的路径，兼容旧目录。TXT 结果在下载接口中会转换为 DOCX，SRT、Markdown 和 JSON 保留原格式。长音频切片保存在本轮临时目录，正常退出、取消或异常返回时清理。进程被强制终止或提交结果不确定时可能留有文件，需按任务和轮次核对后再处理。

## 账号、配额与安全

- 无账号访客可直接访问首页、共享文档库、公开文档详情，以及公开文档关联的转写正文、笔记和结果下载。
- 登录用户首次进入文集时，如果个人文档库为空，页面自动展示共享文档库；之后仍可主动进入“我的文档库”创建内容。
- 我的文档库、个人主页、反馈、任务提交和所有写操作继续要求登录；页面会先询问是否前往登录，取消后可留在当前页面继续浏览。
- 登录、注册或游客登录成功后，会返回触发登录前的页面。退出账号后返回公开首页，而不是强制停留在登录页。
- 匿名访问私有文档或非公开任务时返回 `401` 并触发登录提示；已登录但无权限时返回 `403`。公开访问不会放宽创建、编辑、收藏、重试等写权限。
- 角色层级：`guest < user < admin < top`。
- 首次访问可自动创建游客账号；游客可升级为正式账号。
- 登录态使用端口隔离的 HttpOnly Cookie，默认 `SameSite=Lax`。
- 普通账号最多 8 个会话；TOP 账号仅允许本机登录且限制单会话。
- 识别前按音频秒数乘模型倍率后向上取整，最少预占 1 秒。本地 y2w ASR 倍率为 `0.1`，TOP 不消耗额度。剩余额度扣除已用和进行中的预占。
- 任务完成、结果路径和配额结算在同一事务内提交。取消、失败、超时和删除进行中的任务会释放预占。删除已完成任务保留结算记录。跨月任务归入预占月，月度汇总已刷新时只更新原月流水。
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

### API

[存活和就绪检查](#切换与验收)用于运维。业务接口按以下路径分组。

- `/api/tasks`：任务上传、URL 提交、查询、取消、重试和结果下载；发布在公共文档库中的任务支持匿名只读访问。
- `/api/auth`：游客、登录、注册、短信、验证码和密码重置。
- `/api/user`：个人资料、默认 ASR、配额和用户管理。
- `/api/documents`：文档库、共享、收藏、排序和可见性设置；共享列表、搜索、公开详情和公开文档列表为匿名只读接口。
- `/api/feedback`：反馈会话、关联任务、附件和未读状态。
- `/api/history`：记录、搜索和查询当前用户的文档阅读历史。
- `/api/agent`：站内助手的可用性与配额、对话（SSE 流式）、丢弃会话。
- `/api/asr/models`：前端可用的 ASR 模型列表。

接口参数与实时响应模型请直接查看开发环境的 Swagger `/docs`，避免维护一份容易过期的手工接口清单。

## 验证与开发约定

### 一键隔离回归

先按[快速开始](#快速开始)安装依赖并配置 `backend/.env`。确认 FFmpeg 和 ffprobe 在 PATH 中，首次运行再安装 Ruff 和 Chromium。

```powershell
.\.venv\Scripts\python.exe -m pip install ruff
Push-Location frontend
npx playwright install chromium
Pop-Location
```

在仓库根目录选择一种模式。若 Ruff 只装在虚拟环境里，先激活该环境，供脚本按名称调用。

```powershell
.\.venv\Scripts\Activate.ps1
.\verify.ps1                       # 常规回归，跳过 MySQL 专项
# 完整回归，按本机安装位置调整可执行文件路径
.\verify.ps1 -MySqlD 'D:\d-work\services\mysql-8.0.46-winx64\bin\mysqld.exe'
```

完整模式使用临时数据目录和随机本机端口启动独立 MySQL，分别为并发、迁移和完整应用启动建立三个空库。退出时清理临时实例。助手的设置写入、笔记和上传使用临时 SQLite，模型回复由测试环境模拟。发布演练在临时目录模拟 Windows 服务控制和 HTTP 响应，不启停生产服务。

2026-12-15 的完整回归共通过 275 项。下表记录当次范围，后续以脚本实际输出为准。

| 范围 | 通过项数 | 重点 |
| --- | ---: | --- |
| 后端与 MySQL | 59 | 旧库升级、迁移中断恢复、并发锁、额度结算、连续启动及就绪检查 |
| 语言与助手 | 65 + 54 | 文本语言一致性、工具选择约束、权限和设置写入 |
| 浏览器专项与界面 | 17 + 74 | 切换账号、慢响应、长文轮询、笔记编辑、桌面及移动布局、分片上传 |
| 发布演练 | 6 | 在途任务拦截、启动崩溃、存储故障、首页版本不符、进程不符、切换成功 |

### 单独运行检查

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend/app backend/tests
Push-Location backend
..\.venv\Scripts\python.exe -m unittest discover -s tests -v   # 列表、任务轮次、配额、文件和恢复
..\.venv\Scripts\python.exe -m app.scripts.benchmark_io        # 临时 SQLite 和 ASGI 应用，测量搜索、详情、编辑、索引追平和轮询响应大小
..\.venv\Scripts\python.exe -m app.scripts.check_language
Pop-Location

Push-Location frontend
npm run themes:audit
npm run verify:races                 # 构建到 .verify/races，验证账号切换、组件加载、翻页、轮询、笔记保存与冲突处理
Pop-Location
```

单独执行 unittest 时，MySQL 测试默认跳过。建议使用上方的临时实例方式。手动测试需要分别设置 `Y2W_TEST_MYSQL_URL`、`Y2W_TEST_MIGRATION_URL`、`Y2W_TEST_STARTUP_URL`，每项使用独立的新建空库，库名为 `y2w_test_` 加 12 位小写十六进制字符，账号仅有该库权限。禁止使用业务库。

> 本地验证使用 `npm run verify:races` 或 `npm run build -- --outDir .verify/races`，避免改动工作区的 `frontend/dist/`，该目录会影响开发后端的静态文件挂载。Windows 生产服务使用冻结包，发布流程见上文。

### 第四阶段性能对比（2026-12-14）

以冻结包 `20261214-170325` 为基线。Chromium 在独立浏览器上下文中使用模拟接口，按页面实际请求的本地 JS 和 CSS 去重，逐文件 gzip 后相加。结果可用 `verify:races` 中的体积输出跟踪。此处未测公网加载时间，编辑器和 Mermaid 的下载开销推迟到首次编辑或显示图表时。

| 场景 | 基线 | 优化后 |
| --- | ---: | ---: |
| 已登录首页的身份、配置、额度、未读数请求合计 | 11 次 | 4 次 |
| 首页 JS + CSS | 516,797 B | 326,795 B |
| 正文详情 JS + CSS | 523,050 B | 333,195 B |
| 无图表笔记预览 JS + CSS | 1,063,360 B | 510,845 B |

重新生成优化文本时，前端每次收到状态响应后等待 3 秒再查，以免慢请求堆积。请求沿用详情接口和文档库鉴权，增加 `summary_only=true`。正常完成后仅在结果文件版本变化时重新读取一次全文。原有详情请求默认仍返回正文，无需数据库迁移。

`benchmark_io` 的 `poll_bytes` 使用 9 万字原文、9 万字优化结果和 1,000 个时间片，对比同一任务处理中两种响应的未压缩正文。本次测量完整详情为 895,824 B，状态响应为 106 B。具体大小随任务编号和元数据长度变化。

### 浏览器端到端验证

日常回归优先使用上面的隔离环境。直接运行 `npm run verify:ui` 会访问目标服务，可能调用付费模型、创建笔记或上传测试文件。请使用专用测试账号和任务，并确认 `VERIFY_BASE` 指向预期环境。

```powershell
$env:VERIFY_BASE="http://127.0.0.1:3001"         # 开发前端，代理到测试后端 8001
$env:VERIFY_COOKIE="y2w_token_8001"               # 与测试后端端口一致
$env:VERIFY_TOKEN="<测试账号的会话值>"             # 脚本不自己登录
$env:VERIFY_TASK="<一个已完成任务 ID>"               # 任务页/横屏段需要
Set-Location frontend
npx playwright install chromium      # 首次
npm run verify:ui
```

它会打开 Chromium，跑桌面 1440×900、移动 390×844、桌面任务页、横屏手机 844×390 以及助手卡片、悬浮球和笔记交互检查（失败任务行的「查看」入口用接口打桩保证确定性）
（首页渲染、助手球位置与遮挡、面板不透明度、层级、流式回答、无未捕获异常）。加 `$env:VERIFY_UPLOAD="1"`
还会跑首页上传完整回归：用生成的 1 秒静音 WAV 走真实分片上传、断言任务创建成功后立即删除清理。

> 这类验证不是可选的：`npm run build` 通过不代表页面能跑。未绑定的变量在打包时不会报错，浏览器
> 里才会 `ReferenceError`；而自绘按钮缺少 `appearance: none`、悬浮控件断点和阅读快捷栏不一致这类问题，
> 只有真开浏览器、并且真的模拟对应视口才看得出来。截图输出在 `frontend/.verify/`（已 gitignore）。

涉及主题改动时，`npm run themes:gen` 由暗夜基线重新派生其余四套主题（`npm run themes:dry` 只打印不落盘）。

涉及并发调度时，还应验证超过并发上限的批量任务、排队取消、服务重启清理和数据库连接池占用。

## 更新记录

详细版本说明见 [`更新公告.md`](更新公告.md)。

## License

[木兰宽松许可证，第 2 版（MulanPSL-2.0）](LICENSE)
