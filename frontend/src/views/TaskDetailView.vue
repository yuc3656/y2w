<template>
  <div class="task-detail-view" v-loading="loading">
    <button class="quiet-action back-link" @click="handleBack">
      <el-icon><Back /></el-icon>{{ readerLibrary?.title || '返回任务列表' }}
    </button>

    <div v-if="task || readerActive" class="reader-layout">
      <!-- 阅读快捷栏现在常驻：文档集里那套（文档目录 / 笔记目录 / 上一篇 /
           下一篇）保持原设计，而它的每个入口都按"当前真的有没有内容"来决定
           渲不渲染 —— 没有文档集就没有文档目录和上下篇，读优化文本 / 原始转写
           时也没有目录（这两种内容没有标题可锚）。所以"非文档集进来时功能缩减"
           不需要第二套组件，条件渲染天然就是缩减版。 -->
      <ReaderSidebar
        ref="readerSidebarRef"
        :library="readerLibrary"
        :items="readerItems"
        :current-item-id="readerCurrentItem?.item_id"
        :previous-item="readerPreviousItem"
        :next-item="readerNextItem"
        :loading="readerLoading"
        :has-note="Boolean(task?.content_availability?.note)"
        :readable="canEnterReading"
        :text-reading="readingPureText"
        :reading-open="noteReadingOpen"
        @navigate="navigateReaderItem"
        @back="handleBack"
        @panel-change="handleReaderPanelChange"
        @panel-sync="syncReaderPanel"
        @toggle-reading="toggleNoteReadingFromRail"
      />

      <div v-if="task" ref="taskContentRef" class="task-content">
      <header class="document-title">
        <h1>{{ task.smart_title || task.original_filename }}</h1>
        <div class="document-meta">
          <span>{{ statusLabel(task.status) }}</span>
          <span v-if="task.duration">{{ formatDuration(task.duration) }}</span>
          <span v-if="task.created_at">{{ formatTime(task.created_at) }}</span>
          <button class="quiet-action info-toggle-btn" :aria-expanded="infoExpanded" @click="infoExpanded = !infoExpanded">
            {{ infoExpanded ? '收起信息' : '任务信息' }} <el-icon><ArrowDown /></el-icon>
          </button>
        </div>
        <p v-if="task.error_message" class="failure-message">{{ task.error_message }}</p>
        <dl v-if="infoExpanded" class="document-data">
          <div><dt>任务ID</dt><dd>{{ task.task_id }}</dd></div>
          <div><dt>原始标题</dt><dd>{{ task.original_filename }}</dd></div>
          <div><dt>类型</dt><dd>{{ task.task_type === 'url' ? '网址提取' : '上传文件' }}</dd></div>
          <div><dt>文件大小</dt><dd>{{ formatFileSize(task.file_size) }}</dd></div>
          <div><dt>识别引擎</dt><dd>{{ task.asr_model || '-' }}</dd></div>
          <div><dt>更新时间</dt><dd>{{ task.updated_at ? formatTime(task.updated_at) : '-' }}</dd></div>
          <div v-if="task.source_url"><dt>来源网址</dt><dd><a :href="task.source_url" target="_blank" rel="noopener noreferrer">{{ task.source_url }}</a></dd></div>
        </dl>
      </header>

      <!-- 失败任务重试 -->
      <div v-if="task.status === 'failed' && canManageTask" class="retry-action-bar anim-fade-up-d1">
        <button class="retry-btn-primary" @click="handleRetry" :disabled="retrying">
          <el-icon :size="18"><RefreshRight /></el-icon>
          <span>{{ retrying ? '重试中...' : '重新转写' }}</span>
        </button>
        <button v-if="task.user_no === authState.user?.user_no" class="feedback-task-btn" @click="router.push({ path: '/feedback', query: { new: '1', task_id: task.task_id } })">
          <el-icon :size="17"><ChatDotRound /></el-icon>
          <span>反馈此问题</span>
        </button>
        <p class="retry-hint">将使用{{ task.task_type === 'url' ? '原始视频链接' : '已上传的文件' }}重新处理</p>
      </div>

      <!-- 处理中提示 -->
      <el-card v-if="task.status === 'processing' || task.status === 'pending' || task.status === 'queued'" class="progress-card anim-fade-up-d2" shadow="hover">
        <div class="processing-info">
          <div class="processing-icon-wrap">
            <span class="ink-pulse" role="status" aria-label="处理中"></span>
          </div>
          <p class="processing-title">{{ task.status === 'pending' || task.status === 'queued' ? '任务排队中，请稍候...' : '正在处理中，请稍候...' }}</p>
          <p class="processing-sub">页面会自动刷新状态</p>
        </div>
      </el-card>

      <section v-if="task.status === 'completed'" class="result-card">
        <nav class="view-mode-tabs ink-tabs" aria-label="转写结果">
          <button v-for="tab in viewTabs" :key="tab.value" class="view-mode-tab"
            :class="{ active: viewMode === tab.value }" :aria-pressed="viewMode === tab.value"
            @click="changeViewMode(tab.value)">{{ tab.label }}</button>
        </nav>

          <!-- 笔记 -->
          <TaskNotePanel
            v-if="notePanelOpened"
            v-show="viewMode === 'note'"
            :key="`${taskId}:${libId || ''}`"
            ref="notePanelRef"
            :task-id="taskId"
            :lib-id="libId"
            :active="viewMode === 'note'"
            :reading-open="noteReadingOpen"
            @update:readingOpen="handleNoteReadingOpenChange"
            :catalog-target="catalogTarget"
            :catalog-visible="readerPanel === 'note'"
            :get-catalog-context="getReadingCatalogContext"
            @reading-note="handleReadingNote"
          />

        <!-- 优化文本 -->
          <div v-show="viewMode === 'optimized'" class="text-content">
            <div class="hover-actions">
              <button v-if="canManageTask && task.status === 'completed'" class="text-act-btn retry-opt-btn" @click="handleRetryOptimization" :disabled="retryingOpt" title="重新生成优化文本">
                <el-icon :size="12"><RefreshRight /></el-icon>
                {{ retryingOpt ? '生成中...' : (task.optimized_text ? '重新生成' : '重试') }}
              </button>
              <button class="text-act-btn" @click="copyText(task.optimized_text, '优化文本')" title="复制">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                复制
              </button>
              <button v-if="optimizedCharCount" class="text-act-btn" @click="startReadingKind('optimized')" title="用阅读模式看这份优化文本">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h7v14H4zM13 5h7v14h-7z"/></svg>
                阅读模式
              </button>
            </div>
            <article class="transcript-prose" :class="{ 'is-indented': optimizedCharCount }">
              <p v-for="(paragraph, index) in optimizedParagraphs" :key="index">{{ paragraph }}</p>
            </article>
            <small v-if="optimizedCharCount" class="text-meta">{{ optimizedCharCount.toLocaleString() }} 字</small>
          </div>
          <!-- 原始转写 -->
          <div v-show="viewMode === 'raw'" class="text-content">
            <div class="hover-actions">
              <button class="text-act-btn" @click="copyText(task.formatted_transcript || task.transcript, '转写内容')" title="复制">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                复制
              </button>
              <button v-if="rawCharCount" class="text-act-btn" @click="startReadingKind('raw')" title="用阅读模式看原始转写">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h7v14H4zM13 5h7v14h-7z"/></svg>
                阅读模式
              </button>
            </div>
            <article class="transcript-prose">
              <p v-for="(paragraph, index) in rawParagraphs" :key="index">{{ paragraph }}</p>
            </article>
            <small v-if="rawCharCount" class="text-meta">{{ rawCharCount.toLocaleString() }} 字</small>
          </div>
          <div v-show="viewMode === 'utterances'" class="utterances-content">
            <div v-for="(utt, index) in task.utterances" :key="index" class="speech-line">
              <time>{{ formatMsToTime(utt.start_time) }} – {{ formatMsToTime(utt.end_time) }}</time>
              <p>{{ utt.text }}</p>
            </div>
            <div v-if="!(task.utterances && task.utterances.length)" class="empty-text">
              暂无时间轴数据<template v-if="task.asr_model === 'sensevoice'">（y2w ASR 不支持时间轴，可切换豆包 ASR 重新提交转写任务）</template>
            </div>
          </div>
      </section>

      <footer v-if="task.status === 'completed'" class="export-card">
        <h2>导出文稿</h2>
        <div class="export-actions">
          <el-button type="success" @click="downloadResult('txt')" class="export-btn">
            <el-icon><Document /></el-icon>
            下载原始转写
          </el-button>
          <el-button type="primary" @click="downloadResult('optimized')" class="export-btn">
            <el-icon><Notebook /></el-icon>
            下载优化文本
          </el-button>
          <el-button
            class="export-btn export-btn-default"
            :disabled="!task?.content_availability?.note"
            :title="task?.content_availability?.note ? '下载笔记（Markdown）' : '该任务暂无笔记'"
            @click="downloadResult('note')"
          >
            <el-icon><Memo /></el-icon>
            下载笔记
          </el-button>
          <el-button type="warning" @click="downloadResult('srt')" class="export-btn">
            <el-icon><Film /></el-icon>
            下载 SRT 字幕
          </el-button>
          <el-button @click="downloadResult('json')" class="export-btn export-btn-default">
            <el-icon><Coin /></el-icon>
            下载 JSON
          </el-button>
        </div>
      </footer>
      </div>
    </div>
    <SharedShelf :exclude="libId" />

    <!-- 全屏阅读浮层。挂在视图层而不是笔记面板里：面板带 :key="taskId:libId"，
         从快捷栏翻上一篇/下一篇时会被整体重建，浮层跟着卸载就会出现
         "换篇时短暂跳出阅读模式、页面闪一下"。放这里它跨文档存活，
         换篇只更新 content，浮层自己走淡出淡入（见 NoteReadingMode 的 nr-swap）。

         为什么要 v-if="readingDoc.content" 而不是 v-if="noteReadingOpen"：
         前者只在"确实有正文"时挂载，等于跟随正文的加载时机（笔记那边已经在
         加载 md-editor），不会让没读的人多下一份；后者在关闭的瞬间卸载组件，
         而它的 onBeforeUnmount 判断的是 `if (props.open)` —— 那一刻 prop 已是 false，
         body.note-reading-open 就没人摘掉，整页会卡死滚动。
         换篇时正文不会被清空（见 handleReadingNote / syncTextReadingDoc），
         所以这个条件不会在换篇中途翻假。 -->
    <NoteReadingMode
      v-if="readingDoc.content"
      ref="readingOverlayRef"
      v-model:open="noteReadingOpen"
      :title="readingDoc.title"
      :content="readingDoc.content"
      :indent-paragraphs="readingDoc.kind === 'optimized'"
    />
  </div>
</template>

<script setup>
import { Back, ArrowDown, RefreshRight, ChatDotRound, Document, Notebook, Memo, Film, Coin } from '@element-plus/icons-vue'
import { ref, computed, defineAsyncComponent, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useOptimizationPolling } from '../composables/useOptimizationPolling'
import api from '../utils/api.js'
import { authState, isAdmin } from '../utils/auth'
import SharedShelf from '../components/SharedShelf.vue'
import ReaderSidebar from '../components/ReaderSidebar.vue'
import { useLibraryReaderContext } from '../composables/useLibraryReaderContext.js'
/* 纯文本 → Markdown 的转换刻意不放在 utils/markdown.js：那边顶层就 import 了
   md-editor-v3，从这个视图静态引进来会把预览代码带进普通详情页。 */
import { plainTextToMarkdown } from '../utils/plainText.js'

const route = useRoute()
const router = useRouter()
const taskId = computed(() => String(route.params.taskId || ''))
const libId = computed(() => route.query.lib_id || null)
const TaskNotePanel = defineAsyncComponent(() => import('../components/TaskNotePanel.vue'))
/* 阅读浮层也走异步：它带着 md-editor-v3（约 850KB），静态 import 会把这份体积
   塞进任务详情页的主 chunk，连不看笔记的人也要下载。 */
const NoteReadingMode = defineAsyncComponent(() => import('../components/NoteReadingMode.vue'))
const {
  active: readerActive,
  loading: readerLoading,
  error: readerError,
  library: readerLibrary,
  items: readerItems,
  sortBy: readerSortBy,
  currentItem: readerCurrentItem,
  previousItem: readerPreviousItem,
  nextItem: readerNextItem,
  routeForItem,
} = useLibraryReaderContext(route, router)

const task = ref(null)
const taskContentRef = ref(null)
const isOwner = computed(() => Boolean(authState.user && task.value?.user_no === authState.user.user_no))
const canManageTask = computed(() => isOwner.value || Boolean(isAdmin()))
const loading = ref(false)
const infoExpanded = ref(false)
const viewMode = ref('raw')
const viewTabs = [
  { value: 'note', label: '笔记' },
  { value: 'optimized', label: '优化文本' },
  { value: 'raw', label: '原始转写' },
  { value: 'utterances', label: '逐句时间轴' },
]
const viewPriority = viewTabs.map(tab => tab.value)
/* 标签页 → 阅读内容类型。逐句时间轴暂时不进阅读模式，所以没有映射（空串）。 */
const TAB_TO_READING_KIND = { note: 'note', optimized: 'optimized', raw: 'raw', utterances: '' }
/* 右下角字数徽标：只做展示，不计空白（空格/换行），与「字数」的直觉一致 */
const countChars = (text) => String(text || '').replace(/\s+/g, '').length
const optimizedCharCount = computed(() => countChars(task.value?.optimized_text))
const rawCharCount = computed(() => countChars(task.value?.formatted_transcript || task.value?.transcript))
const notePanelOpened = ref(false)
const notePanelRef = ref(null)
/* 左侧侧栏：文档目录与笔记目录共用同一个壳（ReaderSidebar），
   所以两个目录天然互斥 —— 之前笔记目录是独立浮层，两边能同时打开。 */
const readerSidebarRef = ref(null)
const readerPanel = ref('documents')
/* 侧栏留给笔记目录的挂载点，交给 TaskNotePanel 把 MdCatalog Teleport 进去 */
const catalogTarget = ref(null)

/* 侧栏切到哪个面板由它自己维护，这里只关心"是不是笔记目录"（决定标签页跟随） */
/* 阅读模式开关提到这里持有：面板会被 :key 重建，状态留在面板里一翻页就丢。
   见 TaskNotePanel 与 NoteReadingMode 顶部关于这条的注释。
   入口有三个：笔记面板里那颗按钮、两个纯文本标签页的悬浮操作条、
   以及阅读快捷栏上的开关（见 toggleNoteReadingFromRail）。 */
const noteReadingOpen = ref(false)
/* 全屏阅读浮层挂在视图层（见模板）。换篇期间正文来源会先断一下、接口还没回来：
   这时保留上一篇的正文，等新内容到了再淡出淡入地换掉，避免中间出现白屏。 */
const readingOverlayRef = ref(null)

/* ===== 阅读模式的内容模型 =====
   以前浮层只服务笔记，现在笔记 / 优化文本 / 原始转写都能进。两种正文的差别只
   在"喂进去的字符串"：笔记本来就是 Markdown；优化文本和原始转写是纯文本，
   先过 utils/plainText.js 的 plainTextToMarkdown 再交给同一个 MdPreview ——
   字号 / 对齐 / 行宽 / 主题 / 进度条 / 快捷键于是全部天然共用，不用为纯文本
   再写一套渲染器。 */
/* 当前在读哪种内容。关闭后**不清空**：所有判断都带上 noteReadingOpen 这个前提，
   这样"退出 → 再点同一颗按钮"能立刻拿回同一份正文。 */
const readingKind = ref('')
const readingDoc = ref({ kind: '', title: '', content: '' })

/* 正文来源。原始转写优先用后端排版好的 formatted_transcript（一句一行 + 段落空行），
   它比 transcript 更适合阅读；没有时才退回原始转写。 */
const optimizedSource = computed(() => String(task.value?.optimized_text || ''))
const rawSource = computed(() => String(task.value?.formatted_transcript || task.value?.transcript || ''))

// 空行决定段落，逐句换行原样保留。复制、导出仍然使用源文本。
function paragraphs(source, empty) {
  return (source || empty).replace(/\r\n?/g, '\n').split(/\n(?:[ \t]*\n)+/)
}
const optimizedParagraphs = computed(() => paragraphs(optimizedSource.value, '暂无优化文本'))
const rawParagraphs = computed(() => paragraphs(rawSource.value, '暂无转写内容'))

/* 正在读纯文本：侧栏据此整块隐藏目录入口（这两种内容没有标题可锚） */
const readingPureText = computed(() => noteReadingOpen.value
  && (readingKind.value === 'optimized' || readingKind.value === 'raw'))
/* 三种内容里至少有一种可读：快捷栏那颗"阅读模式"按钮据此决定是否置灰 */
const canEnterReading = computed(() => ['note', 'optimized', 'raw']
  .some(kind => isViewAvailable(task.value, kind)))

function readingTitleFor(kind) {
  const heading = task.value?.smart_title || task.value?.original_filename || '任务'
  if (kind === 'optimized') return `${heading} · 优化文本`
  if (kind === 'raw') return `${heading} · 原始转写`
  return readingDoc.value.title
}

/* 把纯文本正文同步进浮层。换篇时有一小段 task 为空的窗口 —— 那时**保留**上一篇的
   正文，等新任务回来再换（浮层自己走 nr-swap 淡入淡出）；否则 v-if 会先翻假，
   整层卸载再挂回来，阅读状态就断了（body 的滚动锁也跟着抖一下）。 */
function syncTextReadingDoc() {
  const kind = readingKind.value
  if (kind !== 'optimized' && kind !== 'raw') return
  if (!task.value) return
  const source = kind === 'optimized' ? optimizedSource.value : rawSource.value
  if (!source.trim()) {
    /* 这篇没有该内容（或优化文本正在重新生成）：先关浮层，再清正文 */
    noteReadingOpen.value = false
    readingDoc.value = { kind: '', title: '', content: '' }
    return
  }
  readingDoc.value = { kind, title: readingTitleFor(kind), content: plainTextToMarkdown(source) }
}

/* 面板常驻（v-show）且只在 activeNote 变化时上报，所以"取一份最新的笔记正文"
   得主动问它要 —— 否则先读原始转写、再回头读笔记时，浮层里还留着上一种内容。 */
function currentNoteDoc() {
  const payload = notePanelRef.value?.getReadingNote?.()
  if (!payload) return null
  return { kind: 'note', title: payload.title, content: payload.content || '' }
}

/**
 * 打开指定内容类型的阅读模式。标签页会先切到对应那一页 ——
 * 退出浮层时落在同一份正文上，不会"读着优化文本、回去却看到笔记"。
 */
async function startReadingKind(kind) {
  if (!isViewAvailable(task.value, kind)) return
  /* 同一份内容再点一次 = 退出（与快捷栏那颗按钮的语义一致） */
  if (noteReadingOpen.value && readingKind.value === kind) {
    noteReadingOpen.value = false
    return
  }
  if (viewMode.value !== kind) {
    await changeViewMode(kind)
    /* changeViewMode 可能被"放弃编辑"的确认框拦下，此时不能继续开浮层 */
    if (viewMode.value !== kind) return
  }
  readingKind.value = kind
  if (kind === 'note') {
    /* 面板可能还没挂载（从别的标签点进来），正文要等它加载完上报；
       浮层本身以"有正文"为挂载条件，所以先拨开关是安全的。 */
    const noteDoc = currentNoteDoc()
    if (noteDoc) readingDoc.value = noteDoc
    noteReadingOpen.value = true
    return
  }
  syncTextReadingDoc()
  noteReadingOpen.value = Boolean(readingDoc.value.content)
}

/**
 * 快捷栏上的阅读模式开关：退出直接关；进入则按**当前标签**对应的内容，
 * 标签是逐句时间轴（不支持阅读模式）时按 笔记 → 优化文本 → 原始转写 的
 * 可用性回退 —— 与 initializeViewMode 的首选顺序一致，结果可预期。
 */
async function toggleNoteReadingFromRail() {
  if (noteReadingOpen.value) {
    noteReadingOpen.value = false
    return
  }
  const preferred = TAB_TO_READING_KIND[viewMode.value] || ''
  const target = preferred && isViewAvailable(task.value, preferred)
    ? preferred
    : ['note', 'optimized', 'raw'].find(kind => isViewAvailable(task.value, kind)) || ''
  if (target) await startReadingKind(target)
}

/* 笔记面板自己那颗"阅读模式"按钮走的是 update:reading-open —— 它只可能请求
   "读笔记"，所以这里顺手把内容类型归位，避免沿用上一次纯文本的 kind。 */
function handleNoteReadingOpenChange(value) {
  if (!value) {
    noteReadingOpen.value = false
    return
  }
  const noteDoc = currentNoteDoc()
  if (noteDoc) readingDoc.value = noteDoc
  readingKind.value = 'note'
  noteReadingOpen.value = true
}

function handleReadingNote(payload) {
  if (!payload) return
  /* 面板常驻（v-show），它随时可能因为笔记内容变化而上报正文。
     正开着纯文本的阅读浮层时这条上报必须让路 —— 否则读原始转写的中途
     正文会被换成笔记。 */
  if (noteReadingOpen.value && readingKind.value !== 'note') return
  readingDoc.value = { kind: 'note', title: payload.title, content: payload.content }
}

/* 笔记目录在阅读模式下要锚到浮层自己的滚动容器，向浮层要上下文 */
function getReadingCatalogContext() {
  return readingOverlayRef.value?.getCatalogContext?.() ?? null
}
let keepReadingOnNextDocument = false
let pollTimer = null
let taskRequestSequence = 0
let preferredViewForNextTask = null
let initializedViewTaskId = ''
let recordedHistoryKey = ''
const retrying = ref(false)
const { retryingOpt, handleRetryOptimization } = useOptimizationPolling({ task, taskId, libId, loadTask })

async function changeViewMode(nextMode) {
  if (nextMode === viewMode.value) return
  if (viewMode.value === 'note' && notePanelRef.value) {
    const canLeave = await notePanelRef.value.confirmDiscard()
    if (!canLeave) return
  }
  if (nextMode === 'note') notePanelOpened.value = true
  viewMode.value = nextMode
}

/**
 * 侧栏面板切换：用户点快捷栏的"笔记目录"时，标签页要跟着切到笔记，
 * 否则目录会指着一份看不见的正文。
 */
/**
 * 侧栏面板切换：用户点快捷栏的「笔记目录」时，标签页要跟着切到笔记，
 * 否则目录会指着一份看不见的正文。
 *
 * 但必须带 hasNote 这个前提：面板存在不等于有正文可看。没有笔记时硬切过去，
 * 用户会看到一屏"该任务暂无笔记"，而且是在大家期望"笔记→优化文本→原始转写
 * 依次向下自动选第一个有内容的"这条规则下最不该出现的结果。
 */
function handleReaderPanelChange(panel) {
  readerPanel.value = panel
  if (panel === 'note' && viewMode.value !== 'note' && task.value?.content_availability?.note) {
    changeViewMode('note')
  }
}

/* 侧栏自己决定的默认面板（例如没有文档集时默认停在笔记目录）：
   只同步状态，绝不动当前标签 —— 那不是用户的操作。 */
function syncReaderPanel(panel) {
  readerPanel.value = panel
}

/* 侧栏节点挂上之后把它的笔记目录挂载点交给 TaskNotePanel */
async function syncCatalogTarget() {
  await nextTick()
  catalogTarget.value = readerSidebarRef.value?.noteSlotEl ?? null
}

async function handleRetry() {
  retrying.value = true
  try {
    await api.post(`/tasks/${taskId.value}/retry`)
    ElMessage.success('任务已重新提交')
    initializedViewTaskId = ''
    await loadTask()
  } catch (e) {
    ElMessage.error(e.message || '重试失败')
    retrying.value = false
  }
}

function isViewAvailable(taskData, mode) {
  const availability = taskData?.content_availability || {}
  if (mode === 'note') return Boolean(availability.note)
  if (mode === 'optimized') return Boolean(availability.optimized ?? taskData?.optimized_text)
  if (mode === 'raw') return Boolean(availability.raw ?? taskData?.transcript)
  if (mode === 'utterances') return Boolean(availability.utterances ?? taskData?.utterances?.length)
  return false
}

function initializeViewMode(taskData) {
  const preferred = preferredViewForNextTask
  const selected = preferred && isViewAvailable(taskData, preferred)
    ? preferred
    : viewPriority.find(mode => isViewAvailable(taskData, mode)) || 'raw'
  viewMode.value = selected
  notePanelOpened.value = selected === 'note'
  /* 从快捷栏翻到一篇"该内容不可用"的文档时，上面那条 preferred 会落到别的 Tab。
     这种情况下要把阅读模式关掉，不能让开关一直挂着 —— 否则用户之后再点
     "笔记" Tab，全屏阅读会莫名其妙自己弹出来。 */
  /* 两侧都要管：开关不能一直挂着，浮层也不能停在一份空文档上。
     （上一段注释说的是"挂着的开关"，这条说的是"正在读的那一篇"。） */
  if (noteReadingOpen.value && TAB_TO_READING_KIND[selected] !== readingKind.value) {
    noteReadingOpen.value = false
  }
  initializedViewTaskId = taskData.task_id
  preferredViewForNextTask = null
}

async function loadTask() {
  const requestedTaskId = taskId.value
  const currentRequest = ++taskRequestSequence
  if (!task.value || task.value.task_id !== requestedTaskId) loading.value = true
  try {
    const params = {}
    if (libId.value) params.lib_id = libId.value
    const data = await api.get(`/tasks/${requestedTaskId}`, { params })
    if (currentRequest !== taskRequestSequence || requestedTaskId !== taskId.value) return
    task.value = data
    if (data.status === 'completed' && initializedViewTaskId !== data.task_id) {
      initializeViewMode(data)
    }
    // 如果正在处理，继续轮询
    if (data.status === 'pending' || data.status === 'queued' || data.status === 'processing') {
      startPolling()
    } else {
      stopPolling()
    }
    return data
  } catch (e) {
    if (currentRequest !== taskRequestSequence) return
    ElMessage.error(e.message || '加载任务详情失败')
    if (['pending', 'queued', 'processing'].includes(task.value?.status) && ![401, 403, 404].includes(e.status)) {
      startPolling()
    }
  } finally {
    if (currentRequest === taskRequestSequence) loading.value = false
  }
}

async function recordCurrentReading() {
  const taskData = task.value
  if (!authState.user || taskData?.status !== 'completed') return
  if (libId.value && !readerCurrentItem.value) return
  const itemId = readerCurrentItem.value?.item_id || ''
  const recordKey = `${taskData.task_id}:${itemId || 'direct'}`
  if (recordedHistoryKey === recordKey) return
  recordedHistoryKey = recordKey
  try {
    await api.put(`/history/${taskData.task_id}`, {
      library_id: libId.value ? Number(libId.value) : null,
      item_id: itemId ? Number(itemId) : null,
      reader_sort: libId.value ? readerSortBy.value : null,
    })
    window.dispatchEvent(new CustomEvent('reading-history:updated'))
  } catch (error) {
    console.error('记录阅读历史失败:', error)
  }
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setTimeout(() => {
    pollTimer = null
    loadTask()
  }, 5000)
}

function stopPolling() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

async function downloadResult(format) {
  try {
    const qs = libId.value ? `?${new URLSearchParams({ lib_id: libId.value })}` : ''
    const resp = await fetch(`/api/tasks/${taskId.value}/download/${format}${qs}`)
    if (!resp.ok) {
      ElMessage.error('下载失败，文件不存在')
      return
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    const disposition = resp.headers.get('Content-Disposition')
    if (disposition) {
      const match = disposition.match(/filename\*?=(?:UTF-8''|")?(.+?)(?:[";]|$)/i)
      if (match) a.download = decodeURIComponent(match[1])
    }
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  } catch {
    ElMessage.error('下载失败，网络错误')
  }
}

function copyText(text, label) {
  if (!text) { ElMessage.warning('暂无内容可复制'); return }
  navigator.clipboard.writeText(text).then(() => {
    ElMessage.success(`${label}已复制`)
  }).catch(() => {
    ElMessage.warning('复制失败')
  })
}

// 格式化工具
function formatFileSize(bytes) {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

function formatDuration(seconds) {
  if (!seconds) return '-'
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  if (m > 60) {
    const h = Math.floor(m / 60)
    return `${h}时${m % 60}分${s}秒`
  }
  return m > 0 ? `${m}分${s}秒` : `${s}秒`
}

function formatTime(isoStr) {
  if (!isoStr) return '-'
  return new Date(isoStr).toLocaleString('zh-CN')
}

function formatMsToTime(ms) {
  if (!ms && ms !== 0) return '--:--'
  const totalSeconds = Math.floor(ms / 1000)
  const h = Math.floor(totalSeconds / 3600)
  const m = Math.floor((totalSeconds % 3600) / 60)
  const s = totalSeconds % 60
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function statusLabel(status) {
  const map = { pending: '等待中', queued: '排队中', processing: '处理中', completed: '已完成', failed: '失败' }
  return map[status] || status
}

function navigateReaderItem(item) {
  if (!item) return
  /* 从左侧快捷栏翻文档时，如果正开着阅读模式，翻过去要接着读 ——
     面板带 :key 会被重建，所以这里打个标记，让 taskId 变化的 watcher
     别把 noteReadingOpen 清掉（其他入口进新任务则必须清，否则会莫名其妙
     自动弹出全屏阅读）。 */
  keepReadingOnNextDocument = noteReadingOpen.value
  router.push(routeForItem(item))
}

function handleBack() {
  if (libId.value) {
    router.push({
      path: `/library/${libId.value}`,
      query: {
        sort_by: readerSortBy.value,
        ...(route.query.tab ? { tab: route.query.tab } : {}),
      },
    })
    return
  }
  router.back()
}

function scrollTaskContentIntoView() {
  if (!taskContentRef.value) return
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

onBeforeRouteUpdate(async (to, from) => {
  const taskChanged = String(to.params.taskId || '') !== String(from.params.taskId || '')
  const libraryChanged = String(to.query.lib_id || '') !== String(from.query.lib_id || '')
  if ((taskChanged || libraryChanged) && viewMode.value === 'note' && notePanelRef.value) {
    return await notePanelRef.value.confirmDiscard()
  }
  return true
})

watch([taskId, libId], async ([newTaskId], oldValues = []) => {
  const oldTaskId = oldValues[0]
  preferredViewForNextTask = oldTaskId && oldTaskId !== newTaskId ? viewMode.value : null
  taskRequestSequence += 1
  stopPolling()
  task.value = null
  notePanelOpened.value = false
  if (keepReadingOnNextDocument) keepReadingOnNextDocument = false
  else noteReadingOpen.value = false
  readerPanel.value = 'documents'
  initializedViewTaskId = ''
  infoExpanded.value = false
  retrying.value = false
  await loadTask()
  if (oldTaskId && oldTaskId !== newTaskId) {
    await nextTick()
    scrollTaskContentIntoView()
  }
}, { immediate: true })

watch(readerError, value => {
  if (value) ElMessage.warning(value)
})

/* 纯文本正文的两条变化来源：换篇（task 换掉）和"优化文本重新生成"（同一篇里
   正文变了）。都走同一条同步路径 —— 浮层开着才跟，关着就不做无用功。 */
watch([optimizedSource, rawSource], () => {
  if (noteReadingOpen.value) syncTextReadingDoc()
})

watch(
  [() => task.value?.task_id, () => task.value?.status, readerCurrentItem, libId],
  recordCurrentReading,
  { flush: 'post' },
)

/* 侧栏挂在 `v-if="task || readerActive"` 的布局里，首屏可能还没挂上；
   它一挂上就把笔记目录的挂载点取过来。 */
watch(readerSidebarRef, syncCatalogTarget, { flush: 'post' })

/* 切走笔记标签时侧栏不该继续停在笔记目录上（目录会指着一份看不见的正文）。
   只在"有文档集"时切回文档目录 —— 没有文档集时侧栏的默认面板本来就是笔记目录
   （见 ReaderSidebar 的 hasLibrary watcher），这里强行改成 documents 只会让
   父级记录的面板和侧栏实际的面板对不上。 */
watch(viewMode, (mode) => {
  if (mode !== 'note' && readerPanel.value === 'note' && readerLibrary.value) {
    readerSidebarRef.value?.showPanel('documents')
    readerPanel.value = 'documents'
  }
}, { flush: 'post' })

onMounted(async () => {
  nextTick(() => { document.querySelectorAll('.clean-back .el-page-header__back').forEach(el => { el.removeAttribute('role'); el.removeAttribute('tabindex'); }) })
  await syncCatalogTarget()
})
onUnmounted(() => {
  taskRequestSequence++
  stopPolling()
})
</script>

<style scoped>
.task-detail-view {
  min-height: 400px;
}

.reader-layout {
  display: flex;
  align-items: flex-start;
  gap: 0;
  margin-top: 16px;
}

.task-content { flex:1; min-width:0 }
.back-link { max-width:100%; white-space:normal; text-align:left; overflow-wrap:anywhere }
.document-title {
  position:relative; isolation:isolate; padding:22px 0 8px;
}
.document-title::before {
  content:""; position:absolute; right:0; top:-30px; bottom:0; width:55%; z-index:-1;
  background:url('/river-voice.webp') 85% 48% / cover; opacity:.42;
  mask-image:linear-gradient(90deg,transparent,black),linear-gradient(transparent,black 47%,transparent);
  mask-composite:intersect; filter:var(--art-filter);
}
.document-title h1 { color:var(--y2w-text-h); font-family:var(--y2w-font); letter-spacing:.015em; font-size:clamp(22px,2.1vw,32px); line-height:1.5; font-weight:650; overflow-wrap:anywhere }
.document-meta { display:flex; align-items:center; flex-wrap:wrap; gap:4px 20px; color:var(--y2w-text-muted); font-size:13px; margin:10px 0 22px }
.document-meta span:first-child,.document-data a { color:var(--y2w-green) }
.info-toggle-btn { margin-left:auto; font-size:13px }
.info-toggle-btn[aria-expanded=true] .el-icon { transform:rotate(180deg) }
.failure-message { color:var(--y2w-danger); overflow-wrap:anywhere }
.document-data { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(225px,100%),1fr)); gap:16px; font-size:14px; padding:16px 0 26px; overflow-wrap:anywhere }
.document-data dt { font-size:12px; color:var(--y2w-text-muted); margin-bottom:4px }
.result-card { background:var(--paper-surface); border-radius:16px; padding:0 clamp(20px,3vw,46px) 22px; box-shadow:var(--river-shadow) }
.view-mode-tabs { border-bottom:1px solid var(--line); margin-bottom:14px }
.view-mode-tab { flex-shrink:0 }
.hover-actions,.export-actions { display:flex; gap:8px; align-items:center; flex-wrap:wrap }
.text-act-btn { display:inline-flex; align-items:center; gap:6px; padding:7px 12px; color:var(--y2w-green); background:transparent; border:0; cursor:pointer; border-radius:7px }
.text-act-btn:hover { background:var(--y2w-green-glow) }
.text-act-btn:disabled { opacity:.55; cursor:wait }
.transcript-prose {
  margin:0 auto;
  max-width:var(--y2w-prose-width);
  padding:24px 0;
  color:var(--y2w-text);
  font-size:var(--y2w-prose-size);
  line-height:var(--y2w-prose-leading);
}
.transcript-prose p { white-space:pre-wrap; text-wrap:pretty }
.transcript-prose.is-indented > p { text-indent:2em }
.transcript-prose p + p { margin-top:var(--y2w-prose-gap) }
.text-meta { display:block; color:var(--y2w-text-muted); text-align:right }
.speech-line { display:flex; gap:30px; padding:15px 0; line-height:1.8; border-bottom:1px solid var(--line) }
.speech-line time { font-size:13px; white-space:nowrap; color:var(--brass); font-variant-numeric:tabular-nums }
.speech-line p { font-size:var(--y2w-prose-size); line-height:var(--y2w-prose-leading) }
.empty-text { text-align:center; color:var(--y2w-text-muted); padding:24px 0 }
.export-card { display:flex; flex-wrap:wrap; align-items:center; gap:20px; margin-top:26px }
.export-card h2 { font-size:16px; color:var(--y2w-text-h) }
.export-actions .export-btn { border:0!important; border-radius:9px!important; color:var(--y2w-green)!important; background:var(--y2w-green-glow)!important; box-shadow:none!important; margin:0; padding:10px; gap:5px; height:auto }
.export-actions .export-btn:hover { background:var(--y2w-green-muted)!important }
.export-actions .export-btn:disabled { opacity:.5 }
@media (max-width:900px) {
  .reader-layout { display:block; margin-top:12px }
  .speech-line { display:block }
  .result-card { padding:0 14px 18px }
  .view-mode-tabs { justify-content:space-between; gap:0 }
  .view-mode-tabs button { font-size:clamp(12px,3.5vw,15px) }
  .document-meta { gap:6px 12px }
  .document-meta .info-toggle-btn { margin-left:0 }
  .export-card { gap:10px }
  .text-act-btn { padding:6px }
}
/* -- Processing -- */
.processing-info {
  text-align: center;
  padding: 20px 12px;
}

.processing-icon-wrap {
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--y2w-green-muted);
  border-radius: var(--y2w-r-lg);
  margin: 0 auto 12px;
}



.processing-title {
  font-size: 14px;
  color: var(--y2w-text-h);
  font-weight: 500;
}

.processing-sub {
  font-size: 12px;
  color: var(--y2w-text-muted);
  margin-top: 8px;
}

/* -- Retry action bar -- */
.retry-action-bar {
  text-align: center;
  padding: 20px 12px;
}
.retry-btn-primary {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 32px;
  font-size: 14px;
  font-weight: 600;
  font-family: var(--y2w-font);
  color: var(--y2w-green);
  background: var(--y2w-green-muted);
  border: 1px solid var(--y2w-green-border-strong);
  border-radius: 20px;
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 0 8px var(--y2w-green-glow), inset 0 1px 0 var(--y2w-deco-1);
}
.retry-btn-primary:hover:not(:disabled) {
  background: var(--y2w-green-surface-hover);
  border-color: var(--y2w-green-border-active);
  color: var(--y2w-text-h);
  box-shadow: 0 0 20px var(--y2w-green-glow-mid);
}
.retry-btn-primary:disabled {
  opacity: 0.5;
  cursor: wait;
}

.feedback-task-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 15px;
  color: var(--y2w-text);
  background: var(--y2w-bg-4);
  border: 1px solid var(--y2w-border-strong);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.feedback-task-btn:hover {
  color: var(--y2w-text-h);
  border-color: var(--y2w-green-border-strong);
  background: var(--y2w-green-surface-soft);
}
.retry-hint {
  font-size: 12px;
  color: var(--y2w-text-muted);
  margin-top: 8px;
}
.result-card { border:1px solid var(--line); border-radius:20px }
@media(min-width:901px) and (max-width:1480px) {
  .reader-layout:has(.reader-sidebar-host.is-collapsed.is-right) { padding-right:47px }
  .reader-layout:has(.reader-sidebar-host.is-collapsed.is-left) { padding-left:47px }
}
@media(max-width:900px) {
  .task-detail-view { padding-bottom:54px }
  .document-title { padding:8px 0 0 }
  .document-title::before { opacity:.26; width:75% }
}
</style>
