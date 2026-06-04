<template>
  <div class="task-detail-view" v-loading="loading">
    <el-page-header @back="$router.push('/')" class="anim-fade-up">
      <template #content>
        <span class="page-title">任务详情</span>
      </template>
    </el-page-header>

    <div v-if="task" class="task-content">
      <!-- 基本信息 -->
      <el-card class="info-card anim-fade-up-d1" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <!-- 档案卡片：圆角卡片+折角+信息行 -->
                <path d="M5 3 H16 L19 6 V20 C19 20.55 18.55 21 18 21 H6 C5.45 21 5 20.55 5 20 V4 C5 3.45 5.45 3 6 3Z" stroke="#2ADB5C" stroke-width="1.6" stroke-linejoin="round" opacity="0.55" />
                <path d="M16 3 V6 H19" stroke="#555" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.35" />
                <line x1="8" y1="10" x2="16" y2="10" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.5" />
                <line x1="8" y1="13" x2="13" y2="13" stroke="#555" stroke-width="1.5" stroke-linecap="round" opacity="0.3" />
                <line x1="8" y1="16" x2="15" y2="16" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.4" />
              </svg>
            </div>
            <span>基本信息</span>
          </div>
        </template>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="任务ID">
            <span class="mono-text">{{ task.task_id }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="智能标题" v-if="task.smart_title" :span="2">
            <span class="smart-title-detail">{{ task.smart_title }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="文件名">{{ task.original_filename }}</el-descriptions-item>
          <el-descriptions-item label="类型">
            <span class="task-type-badge" :class="task.task_type === 'url' ? 'type-url' : 'type-upload'">
              {{ task.task_type === 'url' ? '网址提取' : '文件上传' }}
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="来源网址" v-if="task.source_url" :span="2">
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
          <el-descriptions-item label="ASR 模型">{{ task.asr_model || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ statusLabel(task.status) }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">
            <span class="mono-text">{{ formatTime(task.created_at) }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="更新时间">
            <span class="mono-text">{{ formatTime(task.updated_at) }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="错误信息" v-if="task.error_message" :span="2">
            <span class="error-text">{{ task.error_message }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- 处理中提示 -->
      <el-card v-if="task.status === 'processing' || task.status === 'pending'" class="progress-card anim-fade-up-d2" shadow="hover">
        <div class="processing-info">
          <div class="processing-icon-wrap">
            <svg class="processing-vortex" viewBox="0 0 32 32" width="32" height="32">
              <defs><path id="pp" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
              <g transform="rotate(-20,16,16)">
                <use href="#pp" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)"/>
                <use href="#pp" fill="#555555" opacity="0.55" transform="rotate(300,16,16)"/>
                <use href="#pp" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)"/>
                <use href="#pp" fill="#444444" opacity="0.35" transform="rotate(120,16,16)"/>
              </g>
              <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9"/>
            </svg>
          </div>
          <p class="processing-title">{{ task.status === 'pending' ? '任务排队中，请稍候...' : '正在处理中，请稍候...' }}</p>
          <p class="processing-sub">页面会自动刷新状态</p>
        </div>
      </el-card>

      <!-- 转写结果 -->
      <el-card v-if="task.status === 'completed'" class="result-card anim-fade-up-d2" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <!-- 声波转文字：左侧声波条渐变为右侧文字行 -->
                <rect x="3" y="7" width="2.5" height="10" rx="1.25" fill="#2ADB5C" opacity="0.6" />
                <rect x="6" y="5" width="2.5" height="14" rx="1.25" fill="#2ADB5C" opacity="0.75" />
                <rect x="9" y="8" width="2.5" height="8" rx="1.25" fill="#2ADB5C" opacity="0.5" />
                <line x1="13" y1="8" x2="21" y2="8" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.5" />
                <line x1="13" y1="12" x2="19" y2="12" stroke="#555" stroke-width="1.5" stroke-linecap="round" opacity="0.3" />
                <line x1="13" y1="16" x2="20" y2="16" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.4" />
              </svg>
            </div>
            <span>转写结果</span>
            <div class="header-actions">
              <div class="view-mode-tabs">
                <button
                  v-for="tab in viewTabs"
                  :key="tab.value"
                  class="view-mode-tab"
                  :class="{ active: viewMode === tab.value }"
                  @click="viewMode = tab.value"
                >{{ tab.label }}</button>
              </div>
            </div>
          </div>
        </template>

        <!-- 原始转写 -->
        <transition name="slide-fade" mode="out-in">
          <div v-if="viewMode === 'raw'" key="raw" class="text-content">
            <pre>{{ task.transcript || '暂无转写内容' }}</pre>
          </div>
          <div v-else-if="viewMode === 'optimized'" key="optimized" class="text-content">
            <pre>{{ task.optimized_text || '暂无优化文本' }}</pre>
          </div>
          <div v-else key="utterances" class="utterances-content">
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
            <div v-if="!(task.utterances && task.utterances.length)" class="empty-text">暂无时间轴数据</div>
          </div>
        </transition>
      </el-card>

      <!-- 导出按钮 -->
      <el-card v-if="task.status === 'completed'" class="export-card anim-fade-up-d3" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
                <!-- 向外释放：弧形托盘+向上逸散光点 -->
                <path d="M4 16 C4 16 8 19 12 19 C16 19 20 16 20 16" stroke="#555" stroke-width="1.6" stroke-linecap="round" opacity="0.35" />
                <path d="M4 19 C4 19 8 22 12 22 C16 22 20 19 20 19" stroke="#2ADB5C" stroke-width="1.6" stroke-linecap="round" opacity="0.45" />
                <path d="M12 14 L12 5" stroke="#2ADB5C" stroke-width="1.6" stroke-linecap="round" opacity="0.6" />
                <path d="M12 5 L9 8" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.5" />
                <path d="M12 5 L15 8" stroke="#555" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.3" />
              </svg>
            </div>
            <span>导出下载</span>
          </div>
        </template>
        <div class="export-actions">
          <el-button type="primary" @click="downloadResult('txt')" class="export-btn">
            <el-icon><Document /></el-icon>
            下载 TXT
          </el-button>
          <el-button type="success" @click="downloadResult('srt')" class="export-btn">
            <el-icon><Film /></el-icon>
            下载 SRT 字幕
          </el-button>
          <el-button type="warning" @click="downloadResult('md')" class="export-btn">
            <el-icon><Notebook /></el-icon>
            下载 Markdown
          </el-button>
          <el-button @click="downloadResult('json')" class="export-btn export-btn-default">
            <el-icon><Coin /></el-icon>
            下载 JSON
          </el-button>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../utils/api.js'

const route = useRoute()
const taskId = route.params.taskId

const task = ref(null)
const loading = ref(false)
const viewMode = ref('raw')
const viewTabs = [
  { value: 'raw', label: '原始转写' },
  { value: 'optimized', label: '优化文本' },
  { value: 'utterances', label: '逐句时间轴' },
]
let pollTimer = null

async function loadTask() {
  loading.value = true
  try {
    task.value = await api.get(`/tasks/${taskId}`)
    // 如果正在处理，继续轮询
    if (task.value.status === 'pending' || task.value.status === 'processing') {
      startPolling()
    } else {
      stopPolling()
    }
  } catch (e) {
    ElMessage.error('加载任务详情失败')
  } finally {
    loading.value = false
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

function downloadResult(format) {
  window.open(`/api/tasks/${taskId}/download/${format}`, '_blank')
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

function statusType(status) {
  const map = { pending: 'info', processing: 'warning', completed: 'success', failed: 'danger' }
  return map[status] || 'info'
}

function statusLabel(status) {
  const map = { pending: '等待中', processing: '处理中', completed: '已完成', failed: '失败' }
  return map[status] || status
}

onMounted(loadTask)
onUnmounted(stopPolling)
</script>

<style scoped>
.task-detail-view {
  min-height: 400px;
}

.page-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--y2w-text-h);
  letter-spacing: 0.02em;
}

.task-content {
  margin-top: 16px;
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

/* -- View Mode Tabs -- */
.view-mode-tabs {
  display: inline-flex;
  gap: 6px;
  background: var(--y2w-bg-hover);
  padding: 3px;
  border-radius: var(--y2w-r-sm);
}
.view-mode-tab {
  padding: 3px 10px;
  font-size: 12px;
  font-weight: 500;
  font-family: var(--y2w-font);
  color: var(--y2w-text-muted);
  background: transparent;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  line-height: 1.4;
}
.view-mode-tab:hover {
  color: var(--y2w-text);
  background: var(--y2w-bg-elevated);
}
.view-mode-tab.active {
  color: #fff;
  background: var(--y2w-green);
  box-shadow: 0 1px 4px rgba(42, 219, 92, 0.25);
}

/* -- Text Content -- */
.text-content pre {
  white-space: pre-wrap;
  word-wrap: break-word;
  line-height: 1.6;
  font-size: 13px;
  font-family: var(--y2w-font-mono);
  background: var(--y2w-bg-elevated);
  color: var(--y2w-text-h);
  padding: 12px;
  border-radius: var(--y2w-r-md);
  max-height: 600px;
  overflow-y: auto;
  border: 1px solid var(--y2w-border);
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
  gap: 12px;
  flex-wrap: wrap;
}

.export-btn {
  font-size: 13px !important;
  font-weight: 500 !important;
  min-width: 90px;
}

.export-btn-default {
  background: var(--y2w-btn-bg) !important;
  border-color: var(--y2w-border-light) !important;
  color: var(--y2w-text) !important;
}
.export-btn-default:hover {
  background: var(--y2w-btn-bg-hover) !important;
  border-color: var(--y2w-border-light) !important;
  color: var(--y2w-text-h) !important;
}

/* -- Misc -- */
.mono-text {
  font-family: var(--y2w-font-mono);
  font-size: 12px;
}

.error-text {
  color: var(--y2w-text-muted);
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
  background: rgba(153, 153, 153, 0.12);
  color: var(--y2w-text-muted);
}
.type-url {
  background: var(--y2w-green-muted);
  color: var(--y2w-green);
}

/* -- Source URL -- */
.source-url {
  font-size: 12px;
  display: inline-block;
  max-width: 280px;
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
}

/* 限制 descriptions 表格布局，防止长内容撑开标签列 */
:deep(.el-descriptions__body) {
  table-layout: fixed;
  width: 100%;
}
</style>