<template>
  <div class="home-view">
    <!-- 上传区域 -->
    <el-card class="upload-card anim-fade-up">
      <template #header>
        <div class="card-header">
          <div class="card-header-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
              <!-- 声波吸入漩涡图标 -->
              <circle cx="12" cy="12" r="2" fill="#2ADB5C" opacity="0.9" />
              <path d="M12,12 C10,8 6,4 3,3" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.8" />
              <path d="M12,12 C8,10 4,6 3,12" stroke="#555" stroke-width="1.5" stroke-linecap="round" opacity="0.5" />
              <path d="M12,12 C14,16 18,20 21,21" stroke="#2ADB5C" stroke-width="1.5" stroke-linecap="round" opacity="0.6" />
              <path d="M12,12 C16,14 20,18 21,12" stroke="#555" stroke-width="1.5" stroke-linecap="round" opacity="0.35" />
            </svg>
          </div>
          <span>音视频转文本</span>
          <!-- 模式切换 -->
          <div class="mode-switch">
            <button
              v-for="m in modeOptions"
              :key="m.value"
              class="mode-btn"
              :class="{ active: inputMode === m.value }"
              @click="switchMode(m.value)"
            >
              <el-icon :size="13"><component :is="m.icon" /></el-icon>
              {{ m.label }}
            </button>
          </div>
        </div>
      </template>

      <!-- 上传文件模式 -->
      <el-upload
        v-if="inputMode === 'upload'"
        ref="uploadRef"
        class="upload-area"
        drag
        :auto-upload="false"
        :limit="1"
        :on-change="handleFileChange"
        :on-exceed="handleExceed"
        accept=".mp4,.avi,.mkv,.mov,.mp3,.wav,.flac,.m4a"
      >
        <div class="upload-icon-area">
          <svg class="upload-vortex" viewBox="0 0 32 32" width="100" height="100">
            <defs>
              <path id="up" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/>
              <!-- 底层模糊光晕，增强立体深度 -->
              <filter id="vglow">
                <feGaussianBlur stdDeviation="1.2" result="blur"/>
                <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
              </filter>
            </defs>
            <g transform="rotate(-20,16,16)" filter="url(#vglow)">
              <use href="#up" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)"/>
              <use href="#up" fill="#555555" opacity="0.55" transform="rotate(300,16,16)"/>
              <use href="#up" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)"/>
              <use href="#up" fill="#444444" opacity="0.35" transform="rotate(120,16,16)"/>
            </g>
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9"/>
          </svg>
          <p class="upload-hint">拖拽文件到此处，或 <em>点击上传</em></p>
          <p class="upload-sub">支持 mp4/avi/mkv/mov/mp3/wav/flac/m4a 格式</p>
        </div>
      </el-upload>

      <!-- 网址提取模式 -->
      <div v-if="inputMode === 'url'" class="url-input-area">
        <div class="url-input-wrapper">
          <el-input
            v-model="videoUrl"
            placeholder="粘贴视频网页地址，如 https://www.bilibili.com/video/BV..."
            size="large"
            clearable
            class="url-input"
            @keyup.enter="handleUrlSubmit"
          >
            <template #prefix>
              <el-icon><Link /></el-icon>
            </template>
          </el-input>
        </div>
        <div class="url-hint">
          <el-icon :size="12"><InfoFilled /></el-icon>
          <span>支持 Bilibili 视频链接，系统将自动提取音视频并转写</span>
        </div>
      </div>

      <div class="upload-actions">
        <el-select v-model="selectedModel" placeholder="选择 ASR 模型" class="model-select">
          <el-option
            v-for="model in asrModels"
            :key="model.key"
            :label="model.name + (model.is_default ? '（默认）' : '')"
            :value="model.key"
          />
        </el-select>
        <el-button
          type="primary"
          size="large"
          :loading="uploading"
          :disabled="inputMode === 'upload' ? !selectedFile : !videoUrl"
          @click="inputMode === 'upload' ? handleUpload() : handleUrlSubmit()"
          class="submit-btn"
        >
          <template #icon>
            <el-icon><VideoPlay /></el-icon>
          </template>
          开始转写
        </el-button>
      </div>
    </el-card>

    <!-- 任务列表 -->
    <el-card class="task-list-card anim-fade-up-d2">
      <template #header>
        <div class="card-header">
          <div class="card-header-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
              <!-- 文本行列表图标 -->
              <rect x="3" y="4" width="18" height="2" rx="1" fill="#555" opacity="0.45" />
              <rect x="3" y="9" width="14" height="2" rx="1" fill="#2ADB5C" opacity="0.7" />
              <rect x="3" y="14" width="18" height="2" rx="1" fill="#555" opacity="0.45" />
              <rect x="3" y="19" width="10" height="2" rx="1" fill="#2ADB5C" opacity="0.55" />
            </svg>
          </div>
          <span>转写任务列表</span>
          <el-button default @click="loadTasks" class="refresh-btn">
            <el-icon><Refresh /></el-icon>
            刷新
          </el-button>
        </div>
      </template>

      <el-table :data="tasks" style="width: 100%" v-loading="loading" class="dark-table">
        <el-table-column label="智能标题" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.smart_title" class="smart-title">{{ row.smart_title }}</span>
            <span v-else class="muted-text">{{ row.original_filename }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <span class="task-type-badge" :class="row.task_type === 'url' ? 'type-url' : 'type-upload'">
              {{ row.task_type === 'url' ? '网址' : '上传' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="文件大小" width="120">
          <template #default="{ row }">
            <span class="mono-text">{{ formatFileSize(row.file_size) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="时长" width="100">
          <template #default="{ row }">
            <span class="mono-text">{{ row.duration ? formatDuration(row.duration) : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <span class="status-badge" :class="statusClass(row.status)">
              {{ statusLabel(row.status) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="180">
          <template #default="{ row }">
            <span class="mono-text">{{ formatTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="task_id" label="任务ID" width="200" />
        <el-table-column label="错误信息" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.error_message" class="error-text">{{ row.error_message }}</span>
            <span v-else class="muted-text">-</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <div class="action-btns">
              <el-button
                v-if="row.status === 'completed'"
                default
                size="small"
                @click="$router.push(`/task/${row.task_id}`)"
                class="action-btn"
              >
                <el-icon><View /></el-icon>
                查看
              </el-button>
              <el-popconfirm
                title="确定要删除此任务吗？"
                @confirm="handleDelete(row.task_id)"
              >
                <template #reference>
                  <el-button size="small" class="action-btn action-btn-delete">
                    <el-icon><Delete /></el-icon>
                    删除
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination" v-if="total > pageSize">
        <el-pagination
          layout="prev, pager, next"
          :total="total"
          :page-size="pageSize"
          v-model:current-page="currentPage"
          @current-change="loadTasks"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../utils/api.js'

const uploadRef = ref(null)
const selectedFile = ref(null)
const selectedModel = ref('')
const uploading = ref(false)
const loading = ref(false)
const tasks = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = 20
const asrModels = ref([])
const inputMode = ref('upload')
const videoUrl = ref('')

const modeOptions = [
  { value: 'upload', label: '上传文件', icon: 'UploadFilled' },
  { value: 'url', label: '网址提取', icon: 'Link' },
]

let pollTimer = null

// 加载 ASR 模型列表
async function loadModels() {
  try {
    const data = await api.get('/tasks/config/models')
    asrModels.value = data.models || []
    selectedModel.value = data.default || ''
  } catch (e) {
    console.error('加载模型列表失败', e)
  }
}

// 文件选择
function handleFileChange(file) {
  selectedFile.value = file.raw
}

function handleExceed() {
  ElMessage.warning('一次只能上传一个文件，请先移除已选文件')
}

// 上传文件
async function handleUpload() {
  if (!selectedFile.value) return

  uploading.value = true
  const formData = new FormData()
  formData.append('file', selectedFile.value)
  if (selectedModel.value) {
    formData.append('asr_model', selectedModel.value)
  }

  try {
    const data = await api.post('/tasks/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
    })
    ElMessage.success(data.message || '上传成功，任务已创建')
    selectedFile.value = null
    uploadRef.value?.clearFiles()
    loadTasks()
    startPolling()
  } catch (e) {
    ElMessage.error(e.message || '上传失败')
  } finally {
    uploading.value = false
  }
}

// 切换模式
function switchMode(mode) {
  inputMode.value = mode
  if (mode === 'upload') {
    videoUrl.value = ''
  } else {
    selectedFile.value = null
    uploadRef.value?.clearFiles()
  }
}

// URL 提交
async function handleUrlSubmit() {
  if (!videoUrl.value) return

  // 基本格式校验
  if (!videoUrl.value.startsWith('http://') && !videoUrl.value.startsWith('https://')) {
    ElMessage.warning('请输入有效的视频网址')
    return
  }

  uploading.value = true
  try {
    const data = await api.post('/tasks/url', null, {
      params: { url: videoUrl.value, asr_model: selectedModel.value || undefined },
      timeout: 30000,
    })
    ElMessage.success(data.message || '视频提取任务已创建')
    videoUrl.value = ''
    loadTasks()
    startPolling()
  } catch (e) {
    ElMessage.error(e.message || '创建任务失败')
  } finally {
    uploading.value = false
  }
}

// 加载任务列表
async function loadTasks() {
  loading.value = true
  try {
    const data = await api.get('/tasks/list', {
      params: { page: currentPage.value, page_size: pageSize },
    })
    tasks.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error('加载任务列表失败')
  } finally {
    loading.value = false
  }
}

// 删除任务
async function handleDelete(taskId) {
  try {
    await api.delete(`/tasks/${taskId}`)
    ElMessage.success('任务已删除')
    loadTasks()
  } catch (e) {
    ElMessage.error('删除失败')
  }
}

// 轮询检查进行中的任务
function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(() => {
    const hasProcessing = tasks.value.some(
      (t) => t.status === 'pending' || t.status === 'processing'
    )
    if (hasProcessing) {
      loadTasks()
    } else {
      stopPolling()
    }
  }, 5000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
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

function statusType(status) {
  const map = {
    pending: 'info',
    processing: 'warning',
    completed: 'success',
    failed: 'danger',
  }
  return map[status] || 'info'
}

function statusLabel(status) {
  const map = {
    pending: '等待中',
    processing: '处理中',
    completed: '已完成',
    failed: '失败',
  }
  return map[status] || status
}

function statusClass(status) {
  const map = {
    pending: 'status-pending',
    processing: 'status-processing',
    completed: 'status-completed',
    failed: 'status-failed',
  }
  return map[status] || 'status-pending'
}

onMounted(() => {
  loadModels()
  loadTasks()
})

onUnmounted(() => {
  stopPolling()
})
</script>

<style scoped>
.home-view {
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

/* -- Mode Switch -- */
.mode-switch {
  display: inline-flex;
  gap: 4px;
  background: var(--y2w-bg-hover);
  padding: 3px;
  border-radius: var(--y2w-r-sm);
  margin-left: 12px;
}
.mode-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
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
.mode-btn:hover {
  color: var(--y2w-text);
  background: var(--y2w-bg-elevated);
}
.mode-btn.active {
  color: #fff;
  background: var(--y2w-green);
  box-shadow: 0 1px 4px rgba(42, 219, 92, 0.25);
}

/* -- URL Input Area -- */
.url-input-area {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 24px 0 8px;
}
.url-input-wrapper {
  display: flex;
  align-items: center;
}
.url-input {
  flex: 1;
}
.url-hint {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--y2w-text-muted);
  padding-left: 2px;
}

/* -- Upload Icon Area -- */
.upload-icon-area {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 16px 0 8px;
}
.upload-vortex {
  position: absolute;
  z-index: 0;
  animation: spinSmooth 4s linear infinite;
  filter: drop-shadow(0 0 18px rgba(42,219,92,0.25));
  opacity: 0.35;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}
.upload-hint {
  position: relative;
  z-index: 1;
  font-size: 13px;
  color: var(--y2w-text-muted);
}
.upload-hint em {
  color: var(--y2w-green);
  font-style: normal;
}
.upload-sub {
  position: relative;
  z-index: 1;
  font-size: 11px;
  color: var(--y2w-text-muted);
  opacity: 0.6;
}

/* -- Upload Actions -- */
.upload-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--y2w-border);
  gap: 12px;
}

.model-select {
  width: 200px;
}

.submit-btn {
  min-width: 90px;
  font-size: 13px !important;
  font-weight: 500 !important;
}

/* -- Task List Card -- */
.task-list-card {
  overflow: hidden;
}

.refresh-btn {
  margin-left: auto !important;
  font-size: 13px !important;
}

/* -- Table Cell Styles -- */
.mono-text {
  font-family: var(--y2w-font-mono);
  font-size: 12px;
  color: var(--y2w-text);
}

.status-badge {
  display: inline-block;
  padding: 2px 8px;
  font-size: 12px;
  font-weight: 500;
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-btn-bg);
  border: 1px solid var(--y2w-border);
  color: var(--y2w-text-muted);
  line-height: 1;
}
.status-pending {
  color: var(--y2w-text-muted);
}
.status-processing {
  color: var(--y2w-text-muted);
}
.status-completed {
  color: var(--y2w-text);
}
.status-failed {
  color: var(--y2w-text-muted);
}

.error-text {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.muted-text {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

/* -- Task Type Badge -- */
.smart-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--y2w-text);
}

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

/* -- Action Buttons -- */
.action-btns {
  display: flex;
  gap: 4px;
}

.action-btn {
  font-size: 12px !important;
  font-weight: 500 !important;
}

.action-btn-delete {
  background: var(--y2w-btn-bg) !important;
  border-color: var(--y2w-border) !important;
  color: var(--y2w-text-muted) !important;
}
.action-btn-delete:hover {
  background: var(--y2w-btn-bg-hover) !important;
  border-color: var(--y2w-border-light) !important;
  color: var(--y2w-text) !important;
}

/* -- Pagination -- */
.pagination {
  display: flex;
  justify-content: center;
  margin-top: 10px;
  padding-top: 10px;
}
</style>