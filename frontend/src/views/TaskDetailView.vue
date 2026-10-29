<template>
  <div class="task-detail-view" v-loading="loading">
    <el-page-header @back="handleBack" class="anim-fade-up clean-back">
      <template #icon><el-icon><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg></el-icon></template>
      <template #content>
        <span class="page-title">{{ readerLibrary?.title || '任务详情' }}</span>
      </template>
    </el-page-header>

    <div v-if="task || readerActive" class="reader-layout">
      <!-- 阅读侧栏只在"从文档集进来"时出现：它存在的理由是文档集里的
           文档目录 / 上一篇 / 下一篇，没有文档集时这几个入口全是置灰的，
           留一条半空的栏反而干扰。直接打开任务详情的页面不需要它 ——
           阅读模式的入口在笔记面板自己的工具条上（那里有"阅读模式"按钮）。 -->
      <ReaderSidebar
        v-if="readerActive"
        ref="readerSidebarRef"
        :library="readerLibrary"
        :items="readerItems"
        :current-item-id="readerCurrentItem?.item_id"
        :previous-item="readerPreviousItem"
        :next-item="readerNextItem"
        :loading="readerLoading"
        :has-note="Boolean(task?.content_availability?.note)"
        :reading-open="noteReadingOpen"
        @navigate="navigateReaderItem"
        @back="handleBack"
        @panel-change="handleReaderPanelChange"
        @panel-sync="syncReaderPanel"
        @toggle-reading="toggleNoteReadingFromRail"
      />

      <div v-if="task" ref="taskContentRef" class="task-content">
      <!-- 基本信息 -->
      <el-card class="info-card anim-fade-up-d1" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <path d="M5 3 H15 L19 7 V20 C19 20.55 18.55 21 18 21 H6 C5.45 21 5 20.55 5 20 V4 C5 3.45 5.45 3 6 3Z" style="fill: var(--y2w-green); stroke: var(--y2w-green)" opacity="0.15" stroke-width="1.8" stroke-linejoin="round" />
                <path d="M15 3 V7 H19" style="fill: var(--y2w-control-off); stroke: var(--y2w-control-off)" opacity="0.1" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
                <line x1="8" y1="10.5" x2="16" y2="10.5" style="stroke: var(--y2w-green)" stroke-width="2" stroke-linecap="round" opacity="0.6" />
                <line x1="8" y1="14" x2="13" y2="14" style="stroke: var(--y2w-control-off)" stroke-width="2" stroke-linecap="round" opacity="0.35" />
                <line x1="8" y1="17.5" x2="15" y2="17.5" style="stroke: var(--y2w-green)" stroke-width="2" stroke-linecap="round" opacity="0.45" />
              </svg>
            </div>
            <span>基本信息</span>
            <button class="info-toggle-btn" @click="infoExpanded = !infoExpanded">
              {{ infoExpanded ? '收起' : '展开' }}
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" :class="{ rotated: infoExpanded }">
                <polyline points="6 9 12 15 18 9"/>
              </svg>
            </button>
          </div>
        </template>
        <div class="info-summary">
          <div class="info-summary-item" v-if="task.smart_title">
            <span class="info-summary-label">智能标题</span>
            <el-tooltip :content="task.smart_title" placement="top" :show-after="300" :popper-options="{ modifiers: [{ name: 'computeStyles', options: { adaptive: false } }] }">
              <span class="info-summary-value">{{ task.smart_title }}</span>
            </el-tooltip>
          </div>
          <div class="info-summary-item">
            <span class="info-summary-label">原始标题</span>
            <el-tooltip :content="task.original_filename" placement="top" :show-after="300" :popper-options="{ modifiers: [{ name: 'computeStyles', options: { adaptive: false } }] }">
              <span class="info-summary-value">{{ task.original_filename }}</span>
            </el-tooltip>
          </div>
        </div>
        <div v-if="infoExpanded" class="info-detail">
          <el-descriptions :column="2" border>
            <el-descriptions-item label="任务ID">
              <span class="mono-text">{{ task.task_id }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="类型">
              <span class="task-type-badge" :class="task.task_type === 'url' ? 'type-url' : 'type-upload'">
                {{ task.task_type === 'url' ? '网址提取' : '文件上传' }}
              </span>
            </el-descriptions-item>
            <el-descriptions-item label="来源网址" v-if="task.source_url">
              <el-tooltip :content="task.source_url" placement="top" :show-after="300">
                <a :href="task.source_url" target="_blank" class="source-url">{{ task.source_url }}</a>
              </el-tooltip>
            </el-descriptions-item>
            <el-descriptions-item label="文件大小">
              <span class="mono-text">{{ formatFileSize(task.file_size) }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="时长">
              <span class="mono-text">{{ task.duration ? formatDuration(task.duration) : '-' }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="ASR模型">{{ task.asr_model || '-' }}</el-descriptions-item>
            <el-descriptions-item label="状态">{{ statusLabel(task.status) }}</el-descriptions-item>
            <el-descriptions-item label="创建时间">
              <span class="mono-text">{{ formatTime(task.created_at) }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="更新时间">
              <span class="mono-text">{{ formatTime(task.updated_at) }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="错误信息" v-if="task.error_message">
              <el-tooltip :content="task.error_message" placement="top" :show-after="300">
                <span class="error-text">{{ task.error_message }}</span>
              </el-tooltip>
            </el-descriptions-item>
          </el-descriptions>
        </div>
      </el-card>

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
            <svg class="processing-vortex" viewBox="0 0 32 32" width="32" height="32">
              <defs><path id="pp" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
              <g transform="rotate(-20,16,16)">
                <use href="#pp" style="fill: var(--y2w-green)" opacity="0.9" transform="rotate(30,16,16)"/>
                <use href="#pp" style="fill: var(--y2w-control-off)" opacity="0.55" transform="rotate(300,16,16)"/>
                <use href="#pp" style="fill: var(--y2w-green)" opacity="0.5" transform="rotate(210,16,16)"/>
                <use href="#pp" style="fill: var(--y2w-border-light)" opacity="0.35" transform="rotate(120,16,16)"/>
              </g>
              <circle cx="16" cy="16" r="2.5" style="fill: var(--y2w-green)" opacity="0.9"/>
            </svg>
          </div>
          <p class="processing-title">{{ task.status === 'pending' || task.status === 'queued' ? '任务排队中，请稍候...' : '正在处理中，请稍候...' }}</p>
          <p class="processing-sub">页面会自动刷新状态</p>
        </div>
      </el-card>

      <!-- 转写结果 -->
      <el-card v-if="task.status === 'completed'" class="result-card anim-fade-up-d1" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <!-- 声波转文字：粗实心声波条+粗文字行 -->
                <rect x="3" y="6" width="3.5" height="12" rx="1.75" style="fill: var(--y2w-green)" opacity="0.65" />
                <rect x="7" y="4" width="3.5" height="16" rx="1.75" style="fill: var(--y2w-green)" opacity="0.8" />
                <rect x="11" y="7" width="3.5" height="10" rx="1.75" style="fill: var(--y2w-green)" opacity="0.55" />
                <line x1="16" y1="8" x2="21" y2="8" style="stroke: var(--y2w-green)" stroke-width="2" stroke-linecap="round" opacity="0.6" />
                <line x1="16" y1="12" x2="20" y2="12" style="stroke: var(--y2w-control-off)" stroke-width="2" stroke-linecap="round" opacity="0.35" />
                <line x1="16" y1="16" x2="21" y2="16" style="stroke: var(--y2w-green)" stroke-width="2" stroke-linecap="round" opacity="0.5" />
              </svg>
            </div>
            <span>转写结果</span>
            <div class="header-actions">
              <div class="view-mode-tabs">
                <div class="view-mode-slider" :style="{ left: `calc(3px + ${viewTabIndex} * (100% - 6px) / 4)` }"></div>
                <button
                  v-for="(tab, idx) in viewTabs"
                  :key="tab.value"
                  class="view-mode-tab"
                  :class="{ active: viewMode === tab.value }"
                  @click="changeViewMode(tab.value)"
                >{{ tab.label }}</button>
              </div>
            </div>
          </div>
        </template>

          <!-- 笔记 -->
          <TaskNotePanel
            v-if="notePanelOpened"
            v-show="viewMode === 'note'"
            :key="`${taskId}:${libId || ''}`"
            ref="notePanelRef"
            :task-id="taskId"
            :lib-id="libId"
            :active="viewMode === 'note'"
            v-model:reading-open="noteReadingOpen"
            :catalog-target="catalogTarget"
            :catalog-visible="readerPanel === 'note'"
            :get-catalog-context="getReadingCatalogContext"
            @reading-note="handleReadingNote"
          />

        <!-- 优化文本 -->
          <div v-show="viewMode === 'optimized'" class="text-content">
            <div class="hover-actions">
              <button v-if="canManageTask && task.status === 'completed'" class="text-act-btn retry-opt-btn" @click="handleRetryOptimization" :disabled="retryingOpt || task.optimization_status === 'processing'" title="重新生成优化文本">
                <el-icon :size="12"><RefreshRight /></el-icon>
                {{ retryingOpt || task.optimization_status === 'processing' ? '生成中...' : (task.optimized_text ? '重新生成' : '重试') }}
              </button>
              <button class="text-act-btn" @click="copyText(task.optimized_text, '优化文本')" title="复制">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                复制
              </button>
            </div>
            <pre>{{ task.optimized_text || '暂无优化文本' }}</pre>
            <small v-if="optimizedCharCount" class="text-meta">{{ optimizedCharCount.toLocaleString() }} 字</small>
          </div>
          <!-- 原始转写 -->
          <div v-show="viewMode === 'raw'" class="text-content">
            <div class="hover-actions">
              <button class="text-act-btn" @click="copyText(task.formatted_transcript || task.transcript, '转写内容')" title="复制">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                复制
              </button>
            </div>
            <pre>{{ task.formatted_transcript || task.transcript || '暂无转写内容' }}</pre>
            <small v-if="rawCharCount" class="text-meta">{{ rawCharCount.toLocaleString() }} 字</small>
          </div>
          <div v-show="viewMode === 'utterances'" class="utterances-content">
            <el-timeline v-if="task.utterances && task.utterances.length">
              <el-timeline-item
                v-for="(utt, index) in task.utterances"
                :key="index"
                :timestamp="formatMsToTime(utt.start_time) + ' - ' + formatMsToTime(utt.end_time)"
                placement="top"
              >
                {{ utt.text }}
              </el-timeline-item>
            </el-timeline>
            <div v-if="!(task.utterances && task.utterances.length)" class="empty-text">
              暂无时间轴数据<template v-if="task.asr_model === 'sensevoice'">（y2w ASR 不支持时间轴，可切换豆包 ASR 重新提交转写任务）</template>
            </div>
          </div>
      </el-card>

      <!-- 导出按钮 -->
      <el-card v-if="task.status === 'completed'" class="export-card anim-fade-up-d2" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <!-- 向外释放：粗弧形托盘+粗向上箭头 -->
                <path d="M4 16 C4 16 8 19 12 19 C16 19 20 16 20 16" style="stroke: var(--y2w-control-off)" stroke-width="2.2" stroke-linecap="round" opacity="0.35" />
                <path d="M4 19.5 C4 19.5 8 22.5 12 22.5 C16 22.5 20 19.5 20 19.5" style="stroke: var(--y2w-green)" stroke-width="2.2" stroke-linecap="round" opacity="0.5" />
                <path d="M12 14 L12 4" style="stroke: var(--y2w-green)" stroke-width="2.2" stroke-linecap="round" opacity="0.7" />
                <path d="M12 4 L8.5 7.5" style="stroke: var(--y2w-green)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.55" />
                <path d="M12 4 L15.5 7.5" style="stroke: var(--y2w-control-off)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.3" />
              </svg>
            </div>
            <span>导出下载</span>
          </div>
        </template>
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
      </el-card>

      </div>
    </div>

    <!-- 全屏阅读浮层。挂在视图层而不是笔记面板里：面板带 :key="taskId:libId"，
         从快捷栏翻上一篇/下一篇时会被整体重建，浮层跟着卸载就会出现
         "换篇时短暂跳出阅读模式、页面闪一下"。放这里它跨文档存活，
         换篇只更新 content，浮层自己走淡出淡入（见 NoteReadingMode 的 nr-swap）。

         为什么要 v-if="readingNote.content" 而不是 v-if="noteReadingOpen"：
         前者只在"确实有笔记正文"时挂载，等于跟随笔记面板的加载时机（那边已经在
         加载 md-editor），不会让没看笔记的人多下一份；后者在关闭的瞬间卸载组件，
         而它的 onBeforeUnmount 判断的是 `if (props.open)` —— 那一刻 prop 已是 false，
         body.note-reading-open 就没人摘掉，整页会卡死滚动。
         换篇时正文不会被清空（见 handleReadingNote），所以这个条件不会在换篇中途翻假。 -->
    <NoteReadingMode
      v-if="readingNote.content"
      ref="readingOverlayRef"
      v-model:open="noteReadingOpen"
      :title="readingNote.title"
      :content="readingNote.content"
    />
  </div>
</template>

<script setup>
import { ref, computed, defineAsyncComponent, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../utils/api.js'
import { authState, isAdmin } from '../utils/auth'
import ReaderSidebar from '../components/ReaderSidebar.vue'
import { useLibraryReaderContext } from '../composables/useLibraryReaderContext.js'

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
const viewTabIndex = computed(() => viewTabs.findIndex(t => t.value === viewMode.value))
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

/**
 * 快捷栏上的阅读模式开关，和笔记面板里那个按钮走同一条路：
 * 先切到笔记标签，让面板挂载并把正文上报（浮层要有 content 才会挂载），
 * 再打开浮层。正文要等接口回来，所以这里不 await 内容，只把开关拨上去。
 */
async function toggleNoteReadingFromRail() {
  if (noteReadingOpen.value) {
    noteReadingOpen.value = false
    return
  }
  if (!task.value?.content_availability?.note) return
  if (viewMode.value !== 'note') await changeViewMode('note')
  await nextTick()
  noteReadingOpen.value = true
}
/* 侧栏切到哪个面板由它自己维护，这里只关心"是不是笔记目录"（决定标签页跟随） */
/* 阅读模式开关提到这里持有：面板会被 :key 重建，状态留在面板里一翻页就丢。
   见 TaskNotePanel 与 NoteReadingMode 顶部关于这条的注释。 */
const noteReadingOpen = ref(false)
/* 全屏阅读浮层挂在视图层（见模板），正文由笔记面板上报。
   换篇期间面板会先重建、接口还没回来，此时不上报 → 这里保留上一篇的正文，
   等新笔记到了再淡出淡入地换掉，避免中间出现白屏。 */
const readingOverlayRef = ref(null)
const readingNote = ref({ title: '', content: '' })

function handleReadingNote(payload) {
  if (!payload) return
  readingNote.value = payload
}

/* 笔记目录在阅读模式下要锚到浮层自己的滚动容器，向浮层要上下文 */
function getReadingCatalogContext() {
  return readingOverlayRef.value?.getCatalogContext?.() ?? null
}
let keepReadingOnNextDocument = false
let pollTimer = null
let optimizationPollTimer = null
let optimizationTimeoutTimer = null
let taskRequestSequence = 0
let preferredViewForNextTask = null
let initializedViewTaskId = ''
let recordedHistoryKey = ''
const retrying = ref(false)
const retryingOpt = ref(false)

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

async function handleRetryOptimization() {
  const hasExistingText = Boolean(task.value?.optimized_text?.trim())
  try {
    await ElMessageBox.confirm(
      hasExistingText
        ? '重新生成成功后将替换当前优化文本，是否继续？'
        : '将重新调用模型生成优化文本，是否继续？',
      hasExistingText ? '确认重新生成' : '确认重试',
      {
        confirmButtonText: '继续生成',
        cancelButtonText: '取消',
        type: 'warning',
        lockScroll: false,
      },
    )
  } catch {
    return
  }

  retryingOpt.value = true
  const retryTaskId = taskId.value
  const previousUpdatedAt = task.value?.optimized_updated_at || null
  try {
    await api.post(`/tasks/${retryTaskId}/retry-optimization`)
    ElMessage.success('优化文本重新生成中，请稍候...')
    // 轮询等待优化完成
    stopOptimizationPolling()
    optimizationPollTimer = setInterval(async () => {
      if (taskId.value !== retryTaskId) {
        stopOptimizationPolling()
        retryingOpt.value = false
        return
      }
      await loadTask()
      if (task.value?.optimization_status === 'processing') return

      const currentUpdatedAt = task.value?.optimized_updated_at || null
      if (currentUpdatedAt && currentUpdatedAt !== previousUpdatedAt) {
        stopOptimizationPolling()
        retryingOpt.value = false
        ElMessage.success('优化文本已重新生成')
      } else {
        stopOptimizationPolling()
        retryingOpt.value = false
        ElMessage.error('优化文本生成失败，已保留原结果')
      }
    }, 3000)
    // 长文本会分块处理，最多等待 30 分钟。
    optimizationTimeoutTimer = setTimeout(() => {
      stopOptimizationPolling()
      retryingOpt.value = false
      ElMessage.warning('生成时间较长，请稍后刷新页面查看')
    }, 30 * 60 * 1000)
  } catch (e) {
    ElMessage.error(e.message || '重试失败')
    retryingOpt.value = false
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
  /* 从快捷栏翻到一篇"没有笔记"的文档时，上面那条 preferred 会落到别的 Tab。
     这种情况下要把阅读模式关掉，不能让开关一直挂着 —— 否则用户之后再点
     "笔记" Tab，全屏阅读会莫名其妙自己弹出来。 */
  if (selected !== 'note') noteReadingOpen.value = false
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
  } catch (e) {
    if (currentRequest !== taskRequestSequence) return
    ElMessage.error(e.message || '加载任务详情失败')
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
  pollTimer = setInterval(loadTask, 5000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function stopOptimizationPolling() {
  if (optimizationPollTimer) {
    clearInterval(optimizationPollTimer)
    optimizationPollTimer = null
  }
  if (optimizationTimeoutTimer) {
    clearTimeout(optimizationTimeoutTimer)
    optimizationTimeoutTimer = null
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
  stopOptimizationPolling()
  task.value = null
  notePanelOpened.value = false
  if (keepReadingOnNextDocument) keepReadingOnNextDocument = false
  else noteReadingOpen.value = false
  readerPanel.value = 'documents'
  initializedViewTaskId = ''
  infoExpanded.value = false
  retrying.value = false
  retryingOpt.value = false
  await loadTask()
  if (oldTaskId && oldTaskId !== newTaskId) {
    await nextTick()
    scrollTaskContentIntoView()
  }
}, { immediate: true })

watch(readerError, value => {
  if (value) ElMessage.warning(value)
})

watch(
  [() => task.value?.task_id, () => task.value?.status, readerCurrentItem, libId],
  recordCurrentReading,
  { flush: 'post' },
)

/* 侧栏是 v-if="task || readerActive" 的，首屏可能还没挂上；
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
  stopPolling()
  stopOptimizationPolling()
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
  margin-top: 24px;
}

.page-title {
  font-size: 18px;
  font-weight: 700;
  color: var(--y2w-text-h);
  letter-spacing: 0.02em;
}

.task-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* -- Card Header -- */
.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--y2w-text-h);
  letter-spacing: 0.02em;
}
.card-header-icon {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--y2w-green);
}

.header-actions {
  margin-left: auto;
}

/* -- Info Toggle -- */
.info-toggle-btn {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  font-size: 12px;
  font-family: var(--y2w-font);
  color: var(--y2w-text-muted);
  background: var(--y2w-bg-4);
  border: 1px solid var(--y2w-border-soft);
  border-radius: 6px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.info-toggle-btn:hover {
  color: var(--y2w-green-light);
  border-color: var(--y2w-green-border-strong);
}
.info-toggle-btn svg {
  transition: transform 0.25s var(--y2w-ease);
}
.info-toggle-btn svg.rotated {
  transform: rotate(180deg);
}

.info-summary {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 32px;
  padding: 4px 0;
}
.info-summary-item {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}
.info-summary-label {
  color: var(--y2w-text-muted);
  font-size: 13px;
  white-space: nowrap;
  flex-shrink: 0;
}
.info-summary-value {
  color: var(--y2w-text-h);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.5;
  min-width: 0;
  max-width: 100%;
  display: inline-block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

.info-detail {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--y2w-glass-border);
}

/* -- View Mode Tabs -- 滑块式 */
.view-mode-tabs {
  position: relative;
  display: inline-flex;
  gap: 0;
  background: var(--y2w-bg-2);
  padding: 3px;
  border-radius: var(--y2w-r-sm);
}
.view-mode-slider {
  position: absolute;
  top: 3px;
  left: 3px;
  width: calc((100% - 6px) / 4);
  height: calc(100% - 6px);
  background: var(--y2w-bg-6);
  border: 1px solid var(--y2w-border-stronger);
  border-radius: 6px;
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-8),
    inset 0 -1px 0 var(--y2w-bg-3),
    0 1px 4px var(--y2w-inset-lo);
  transition: left 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 0;
  pointer-events: none;
}
.view-mode-tab {
  position: relative;
  z-index: 1;
  flex: 1;
  min-width: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 500;
  font-family: var(--y2w-font);
  color: var(--y2w-text-muted);
  background: transparent;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  transition: color 0.25s var(--y2w-ease);
  line-height: 1.4;
  white-space: nowrap;
}
.view-mode-tab:hover {
  color: var(--y2w-text);
}
.view-mode-tab.active {
  color: var(--y2w-text-h);
}

/* -- Text Content -- */
.text-content {
  position: relative;
}
.text-content pre {
  white-space: pre-wrap;
  word-wrap: break-word;
  line-height: 1.6;
  font-size: 13px;
  font-family: var(--y2w-font-mono);
  background: var(--y2w-bg-2);
  color: var(--y2w-text-h);
  padding: 12px;
  border-radius: var(--y2w-r-md);
  max-height: 600px;
  overflow-y: auto;
  border: 1px solid var(--y2w-glass-border);
}
.hover-actions {
  position: absolute;
  top: 10px;
  right: 10px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 6px;
  opacity: 0;
  pointer-events: none;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.text-content:hover .hover-actions {
  opacity: 1;
  pointer-events: auto;
}
/* 右下角字数：显隐逻辑与左上角复制按钮一致，只随面板 hover 出现；
   半透明 + 不接收鼠标事件，避免遮挡文字、干扰滚动和选字。 */
.text-meta {
  position: absolute;
  right: 18px;
  bottom: 12px;
  z-index: 2;
  padding: 1px 7px;
  font-size: 11px;
  font-family: var(--y2w-font);
  line-height: 1.5;
  color: var(--y2w-text-muted);
  background: var(--y2w-surface-5);
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-sm);
  backdrop-filter: blur(8px);
  opacity: 0;
  pointer-events: none;
  user-select: none;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.text-content:hover .text-meta {
  opacity: 0.7;
}
/* 触屏没有 hover，否则永远看不到，给一个更淡的常显兜底 */
@media (hover: none) {
  .text-meta {
    opacity: 0.55;
  }
}
.text-act-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  font-size: 11px;
  font-family: var(--y2w-font);
  color: var(--y2w-text-h);
  background: var(--y2w-surface-7);
  border: 1px solid var(--y2w-border-stronger);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  backdrop-filter: blur(8px);
}
.text-act-btn:hover {
  color: var(--y2w-text-h);
  border-color: var(--y2w-green-deep-border);
  background: var(--y2w-green-deep-bg);
}
.retry-opt-btn {
  color: var(--y2w-text-h);
}
.retry-opt-btn:hover {
  background: var(--y2w-warning-bg);
  border-color: var(--y2w-warning-border-strong);
}
.retry-opt-btn:disabled {
  opacity: 0.5;
  cursor: wait;
}

/* -- Utterances -- */
.utterances-content {
  max-height: 600px;
  overflow-y: auto;
  padding: 4px;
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

.processing-vortex {
  animation: spinSmooth 2s linear infinite;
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

/* -- Export -- */
.export-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.export-btn {
  font-size: 13px !important;
  font-weight: 500 !important;
  background: var(--y2w-bg-5) !important;
  border: 1px solid var(--y2w-border-strong) !important;
  border-radius: var(--y2w-r-sm) !important;
  color: var(--y2w-text) !important;
  box-shadow: inset 0 1px 0 var(--y2w-inset-hi), inset 0 -1px 0 var(--y2w-bg-3), inset 1px 0 0 var(--y2w-bg-3), inset -1px 0 0 var(--y2w-bg-3), 0 1px 3px var(--y2w-inset-lo) !important;
}
.el-button.export-btn:hover {
  background: var(--y2w-bg-7) !important;
  border-color: var(--y2w-border-strongest) !important;
  color: var(--y2w-text-h) !important;
  box-shadow: inset 0 1px 0 var(--y2w-bg-8), inset 0 -1px 0 var(--y2w-bg-5), inset 1px 0 0 var(--y2w-bg-5), inset -1px 0 0 var(--y2w-bg-5), 0 2px 6px var(--y2w-shadow-color) !important;
}

@media (max-width: 560px) {
  .card-header {
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .header-actions {
    width: 100%;
    margin-left: 0;
  }
  .view-mode-tabs {
    display: flex;
    width: 100%;
  }
  .view-mode-tab {
    padding: 5px 3px;
    font-size: 11px;
  }
  .export-actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
  .export-btn {
    width: 100% !important;
    margin-left: 0 !important;
  }
}

@media (max-width: 900px) {
  .reader-layout { display: block; }
}

/* -- Misc -- */
.mono-text {
  font-family: var(--y2w-font-mono);
  font-size: 12px;
}

.error-text {
  color: var(--y2w-text-muted);
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.empty-text {
  text-align: center;
  color: var(--y2w-text-muted);
  padding: 20px;
}

/* Progress card */
.progress-card {
  border-color: var(--y2w-green-border) !important;
}

/* -- Task Type Badge -- */
.task-type-badge {
  display: inline-block;
  padding: 1px 6px;
  font-size: 11px;
  font-weight: 500;
  border-radius: 4px;
  line-height: 1.4;
}
.type-upload {
  background: var(--y2w-info-bg);
  color: var(--y2w-text-muted);
}
.type-url {
  background: var(--y2w-green-surface);
  color: var(--y2w-green-deep);
}

/* -- Source URL -- */
.source-url {
  font-size: 12px;
  display: inline-block;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

/* -- Smart Title -- */
.smart-title-detail {
  font-size: 14px;
  font-weight: 500;
  color: var(--y2w-text);
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 详情表格：两列布局，毛玻璃标签 */
.info-detail :deep(.el-descriptions) {
  --el-descriptions-table-border: transparent !important;
}
.info-detail :deep(.el-descriptions__body) {
  background: transparent !important;
}
.info-detail :deep(.el-descriptions__table) {
  table-layout: fixed;
  width: 100%;
  border: none !important;
  border-collapse: separate !important;
  border-spacing: 4px 6px;
}
.info-detail :deep(.el-descriptions__label) {
  position: relative;
  width: 70px;
  background: transparent !important;
  color: var(--y2w-text-muted);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 8px !important;
  vertical-align: middle;
}
.info-detail :deep(.el-descriptions__content) {
  background: transparent !important;
  border: none !important;
  color: var(--y2w-text-h);
  font-size: 13px;
  padding: 5px 8px !important;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.info-detail :deep(.el-descriptions__cell) {
  border: none !important;
}
.info-detail :deep(.el-descriptions__label)::before {
  content: '';
  position: absolute;
  inset: 2px 0;
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-glass-border);
  border-bottom-color: var(--y2w-glass-border);
  border-radius: 6px;
  box-shadow: 0 1px 4px var(--y2w-shadow-color), inset 0 1px 0 var(--y2w-bg-3);
  z-index: -1;
  pointer-events: none;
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
</style>
