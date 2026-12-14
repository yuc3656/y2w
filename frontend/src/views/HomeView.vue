<template>
  <div class="home-view">
    <!-- 上传区域 -->
    <el-card class="upload-card anim-fade-up">
      <template #header>
        <div class="card-header">
          <div class="card-header-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
              <!-- 声波漩涡：实心中心+粗曲线辐射 -->
              <circle cx="12" cy="12" r="3" style="fill: var(--y2w-green)" opacity="0.85" />
              <path d="M12,12 C9,7 5,4 2,3" style="stroke: var(--y2w-green)" stroke-width="2.5" stroke-linecap="round" opacity="0.7" />
              <path d="M12,12 C7,9 3,7 2,12" style="stroke: var(--y2w-control-off)" stroke-width="2.5" stroke-linecap="round" opacity="0.4" />
              <path d="M12,12 C15,17 19,20 22,21" style="stroke: var(--y2w-green)" stroke-width="2.5" stroke-linecap="round" opacity="0.55" />
              <path d="M12,12 C17,15 21,17 22,12" style="stroke: var(--y2w-control-off)" stroke-width="2.5" stroke-linecap="round" opacity="0.3" />
            </svg>
          </div>
          <span>音视频转文本</span>
          <!-- 模式切换 -->
          <div class="mode-switch">
            <div class="mode-slider" :style="{ transform: inputMode === 'url' ? 'translateX(0)' : 'translateX(100%)' }"></div>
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
          <!-- ASR 模型选择 -->
          <el-select
            ref="asrModelSelectRef"
            v-model="selectedAsrModel"
            size="small"
            class="asr-model-select"
            placeholder="请选择ASR模型"
            @change="onAsrModelChange"
          >
            <el-option
              v-for="model in asrModels"
              :key="model.id"
              :label="model.name"
              :value="model.id"
            />
          </el-select>
        </div>
      </template>

      <!-- 网址提取模式 -->
      <div v-if="inputMode === 'url'" class="url-input-area">
        <svg class="url-vortex" viewBox="0 0 32 32" width="70" height="70">
          <defs>
            <path id="urlp" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/>
            <filter id="urlglow">
              <feGaussianBlur stdDeviation="1.2" result="blur"/>
              <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
            </filter>
          </defs>
          <g transform="rotate(-20,16,16)" filter="url(#urlglow)">
            <use href="#urlp" style="fill: var(--y2w-green)" opacity="0.9" transform="rotate(30,16,16)"/>
            <use href="#urlp" style="fill: var(--y2w-control-off)" opacity="0.55" transform="rotate(300,16,16)"/>
            <use href="#urlp" style="fill: var(--y2w-green)" opacity="0.5" transform="rotate(210,16,16)"/>
            <use href="#urlp" style="fill: var(--y2w-border-light)" opacity="0.35" transform="rotate(120,16,16)"/>
          </g>
          <circle cx="16" cy="16" r="2.5" style="fill: var(--y2w-green)" opacity="0.9"/>
        </svg>
        <div class="url-input-wrapper">
          <el-input
            v-model="videoUrl"
            placeholder="粘贴视频链接或分享文案，例如 https://www.bilibili.com/video/BV..."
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
          <span>支持 Bilibili 视频链接，系统将自动提取音频并转写</span>
        </div>
      </div>

      <!-- 上传文件模式 -->
      <el-upload
        v-if="inputMode === 'upload'"
        ref="uploadRef"
        class="upload-area"
        drag
        multiple
        :auto-upload="false"
        :limit="3"
        :on-change="handleFileChange"
        :on-remove="handleFileRemove"
        :on-exceed="handleExceed"
        accept=".mp4,.avi,.mkv,.mov,.mp3,.wav,.flac,.m4a"
      >
        <!-- 左上角提示 -->
        <a class="upload-tip" href="https://snapany.com/zh" target="_blank" @click.stop title="转视频工具推荐">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
        </a>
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
              <use href="#up" style="fill: var(--y2w-green)" opacity="0.9" transform="rotate(30,16,16)"/>
              <use href="#up" style="fill: var(--y2w-control-off)" opacity="0.55" transform="rotate(300,16,16)"/>
              <use href="#up" style="fill: var(--y2w-green)" opacity="0.5" transform="rotate(210,16,16)"/>
              <use href="#up" style="fill: var(--y2w-border-light)" opacity="0.35" transform="rotate(120,16,16)"/>
            </g>
            <circle cx="16" cy="16" r="2.5" style="fill: var(--y2w-green)" opacity="0.9"/>
          </svg>
          <p class="upload-hint">拖拽文件到此处，或 <em>点击上传</em></p>
          <p class="upload-sub">支持 mp4/avi/mkv/mov/mp3/wav/flac/m4a 格式，最多同时3个文件</p>
        </div>
      </el-upload>

      <!-- OSS 加速开关（仅上传模式可见） -->
      <div v-if="inputMode === 'upload'" class="oss-accel-toggle">
        <el-switch
          v-model="ossAccelerated"
          inline-prompt
          active-text="加速"
          inactive-text="直连"
          @change="onOssToggleChange"
        />
        <span class="oss-accel-hint">加速模式文件直传云端，跨地域更快</span>
      </div>

      <div class="upload-actions">
        <button
          class="start-btn"
          :class="{ 'is-loading': uploading, 'is-disabled': inputMode === 'upload' ? !selectedFiles.length : !videoUrl }"
          :disabled="inputMode === 'upload' ? !selectedFiles.length : !videoUrl"
          @click="inputMode === 'upload' ? handleUpload() : handleUrlSubmit()"
        >
          <svg v-if="!uploading" class="start-btn-vortex" viewBox="0 0 32 32" width="18" height="18">
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.9" transform="rotate(0,16,16)"/>
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.5" transform="rotate(120,16,16)"/>
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.3" transform="rotate(240,16,16)"/>
            <circle cx="16" cy="16" r="2" fill="currentColor" opacity="0.95"/>
          </svg>
          <svg v-else class="start-btn-spin" viewBox="0 0 32 32" width="18" height="18">
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.9" transform="rotate(0,16,16)"/>
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.5" transform="rotate(120,16,16)"/>
            <path d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" fill="currentColor" opacity="0.3" transform="rotate(240,16,16)"/>
            <circle cx="16" cy="16" r="2" fill="currentColor" opacity="0.95"/>
          </svg>
          <span>{{ uploading ? (inputMode === 'upload' ? '上传中...' : '处理中...') : '开始转写' }}</span>
        </button>
      </div>
    </el-card>

    <!-- 任务列表 -->
    <el-card class="task-list-card anim-fade-up-d2">
      <template #header>
        <div class="card-header">
          <div class="card-header-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none">
              <!-- 文本行列表：厚实实心圆角条 -->
              <rect x="3" y="3" width="18" height="2.8" rx="1.4" style="fill: var(--y2w-control-off)" opacity="0.5" />
              <rect x="3" y="8" width="13" height="2.8" rx="1.4" style="fill: var(--y2w-green)" opacity="0.75" />
              <rect x="3" y="13" width="18" height="2.8" rx="1.4" style="fill: var(--y2w-control-off)" opacity="0.5" />
              <rect x="3" y="18" width="9" height="2.8" rx="1.4" style="fill: var(--y2w-green)" opacity="0.6" />
            </svg>
          </div>
          <span>转写任务列表</span>
          <el-button size="small" @click="loadTasks" class="refresh-btn">
            <el-icon><Refresh /></el-icon>
            刷新
          </el-button>
        </div>
      </template>

      <!-- 上传中提示条 -->
      <div v-if="Object.keys(uploadingTasks).length > 0" class="upload-warn-bar">
        <el-icon><WarningFilled /></el-icon>
        <span>文件上传中，请勿刷新或关闭页面</span>
      </div>

      <el-table :data="tasks" style="width: 100%" v-loading="loading" class="dark-table" row-key="task_id">
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <!-- 上传中：旋转边框+进度弧长 -->
            <div v-if="row.status === 'uploading'" class="status-spin-wrapper">
              <div class="status-spin-border status-spin-upload" :style="{ '--progress': getUploadProgress(row.task_id) + '%' }"></div>
              <transition name="status-fade" mode="out-in">
                <span v-if="isUploadConfirming(row.task_id)" :key="'c'" class="status-badge status-uploading">确认中</span>
                <span v-else-if="shouldShowProgress(row.task_id)" :key="'p'" class="status-badge status-uploading">{{ getUploadProgress(row.task_id) }}%</span>
                <span v-else :key="'t'" class="status-badge status-uploading">上传中</span>
              </transition>
            </div>
            <!-- 转写中：旋转边框+毛玻璃 -->
            <div v-else-if="row.status === 'processing'" class="status-spin-wrapper">
              <div class="status-spin-border"></div>
              <span class="status-badge status-processing">转写中</span>
            </div>
            <!-- 排队中/等待中：旋转边框（更慢更淡）+毛玻璃 -->
            <div v-else-if="row.status === 'pending' || row.status === 'queued'" class="status-spin-wrapper status-spin-slow">
              <div class="status-spin-border status-spin-border-muted"></div>
              <span class="status-badge status-pending">{{ row.status === 'queued' ? '排队中' : '等待中' }}</span>
            </div>
            <!-- 失败：悬浮显示错误信息 -->
            <el-tooltip
              v-else-if="row.status === 'failed' && row.error_message"
              :content="row.error_message"
              placement="top"
              effect="dark"
              :show-after="300"
            >
              <span class="status-badge" :class="statusClass(row.status)">
                {{ statusLabel(row.status) }}
              </span>
            </el-tooltip>
            <!-- 其他状态 -->
            <span v-else class="status-badge" :class="statusClass(row.status)">
              {{ statusLabel(row.status) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="ASR" width="70" align="center">
          <template #default="{ row }">
            <span v-if="row.asr_model === 'sensevoice'" class="asr-tag asr-y2w">Y2W</span>
            <span v-else class="asr-tag asr-doubao">豆包</span>
          </template>
        </el-table-column>
        <el-table-column label="智能标题" min-width="200" show-overflow-tooltip align="left" header-align="center">
          <template #default="{ row }">
            <span v-if="row.smart_title" class="smart-title">{{ row.smart_title }}</span>
            <el-button
              v-else-if="row.status === 'completed'"
              size="small"
              :disabled="retryingTitles.has(row.task_id)"
              @click="handleRetrySmartTitle(row.task_id)"
              class="action-btn action-btn-retry"
            >
              <el-icon><RefreshRight /></el-icon>
              {{ retryingTitles.has(row.task_id) ? '生成中...' : '重试' }}
            </el-button>
            <span v-else class="muted-text">-</span>
          </template>
        </el-table-column>
        <el-table-column label="原生标题" min-width="200" show-overflow-tooltip align="left" header-align="center">
          <template #default="{ row }">
            <span>{{ row.original_filename }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="90" align="center">
          <template #default="{ row }">
            <span class="task-type-badge" :class="row.task_type === 'url' ? 'type-url' : 'type-upload'">
              {{ row.task_type === 'url' ? '网址' : '上传' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="文件大小" width="120" align="center">
          <template #default="{ row }">
            <span class="mono-text">{{ formatFileSize(row.file_size) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="时长" width="100" align="center">
          <template #default="{ row }">
            <span class="mono-text">{{ row.duration ? formatDuration(row.duration) : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="180" align="center">
          <template #default="{ row }">
            <span class="mono-text">{{ formatTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="task_id" label="任务ID" width="200" align="center" />
        <el-table-column v-if="isAdmin()" label="用户" width="120" align="center">
          <template #default="{ row }">
            <el-tooltip
              v-if="row.user_display_name"
              :content="`用户号: ${row.user_no}`"
              placement="top"
              effect="dark"
            >
              <span class="user-name-cell">{{ row.user_display_name }}</span>
            </el-tooltip>
            <span v-else class="muted-text">-</span>
          </template>
        </el-table-column>
        <el-table-column label="错误信息" min-width="200" show-overflow-tooltip align="center">
          <template #default="{ row }">
            <span v-if="row.error_message" class="error-text">{{ row.error_message }}</span>
            <span v-else class="muted-text">-</span>
          </template>
        </el-table-column>
        <el-table-column
          label="操作"
          :width="operationColumnWidth"
          fixed="right"
          align="center"
          header-align="center"
          class-name="operation-column"
          label-class-name="operation-column"
        >
          <template #default="{ row }">
            <div class="action-btns">
              <!-- 失败任务同样可以进详情：详情页会展示状态、错误信息、来源与重试入口，
                   方便用户在列表里点进去看基本信息，而不是只能重试或反馈 -->
              <el-button
                v-if="row.status === 'completed' || row.status === 'failed'"
                size="small"
                @click="$router.push(`/task/${row.task_id}`)"
                class="action-btn"
              >
                <el-icon><View /></el-icon>
                查看
              </el-button>
              <el-button
                v-if="row.status === 'uploading' || row.status === 'pending' || row.status === 'queued'"
                size="small"
                @click="handleCancelTask(row.task_id, row.status)"
                class="action-btn action-btn-cancel"
              >
                <el-icon><Close /></el-icon>
                取消
              </el-button>
              <el-button
                v-if="row.status === 'failed' && row.user_no === authState.user?.user_no"
                size="small"
                @click="$router.push({ path: '/feedback', query: { new: '1', task_id: row.task_id } })"
                class="action-btn"
              >
                <el-icon><ChatDotRound /></el-icon>
                反馈
              </el-button>
              <el-button
                v-if="row.status === 'failed'"
                size="small"
                @click="handleRetryTask(row.task_id)"
                class="action-btn action-btn-retry"
              >
                <el-icon><RefreshRight /></el-icon>
                重试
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
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { WarningFilled } from '@element-plus/icons-vue'
import api from '../utils/api.js'
import { isAdmin, authState, requireLogin } from '../utils/auth'
import { useTaskUpload } from '../composables/useTaskUpload'

const router = useRouter()
const uploadRef = ref(null)
const selectedFiles = ref([])
const uploading = ref(false)
const loading = ref(false)
const tasks = ref([])

const getOperationButtonCount = (task) => {
  let count = 1 // 删除

  if (task.status === 'completed' || task.status === 'uploading' || task.status === 'pending' || task.status === 'queued') {
    count += 1 // 查看或取消
  }
  if (task.status === 'failed') {
    count += 1 // 查看
    count += 1 // 重试
    if (task.user_no === authState.user?.user_no) count += 1 // 反馈
  }

  return count
}

const operationColumnWidth = computed(() => {
  const maxButtonCount = tasks.value.reduce(
    (maxCount, task) => Math.max(maxCount, getOperationButtonCount(task)),
    1,
  )

  const buttonWidth = 60
  const buttonGap = 4
  const cellPadding = 16
  return maxButtonCount * buttonWidth + (maxButtonCount - 1) * buttonGap + cellPadding
})
const total = ref(0)
const currentPage = ref(1)
const pageSize = 20
const inputMode = ref('url')
const videoUrl = ref('')

// ASR 模型选择
const asrModels = ref([])
const selectedAsrModel = ref(null)
const asrModelSelectRef = ref(null)

// OSS 加速上传开关
const ossAccelerated = ref(false)

// 上传进度追踪：{ taskId: { progress, uploadedBytes, phase, xhr, cancelled } }
// 上传内核抽到 composables/useTaskUpload.js，站内助手的上传卡片共用同一套逻辑
const {
  uploadingTasks,
  uploadFiles,
  cancelUpload,
  progressOf,
  isConfirming: isUploadConfirmingState,
  isUploadingLocally: isUploadingLocallyState,
  stopAllHeartbeats,
} = useTaskUpload({
  onSettled: () => loadTasks(),
})

// 已弹出过失败提示的任务ID集合，避免轮询时重复弹窗
const notifiedFailures = new Set()

const modeOptions = [
  { value: 'url', label: '网址提取', icon: 'Link' },
  { value: 'upload', label: '上传文件', icon: 'UploadFilled' },
]

let pollTimer = null
let listRequest = 0
let listPending = false
let disposed = false

// 文件选择
function handleFileChange(file, fileList) {
  selectedFiles.value = fileList.map(f => f.raw)
}

function handleFileRemove(file, fileList) {
  selectedFiles.value = fileList.map(f => f.raw)
}

function handleExceed() {
  ElMessage.warning('最多同时上传3个文件')
}

// 获取上传进度
function getUploadProgress(taskId) {
  return progressOf(taskId)
}

function isUploadConfirming(taskId) {
  return isUploadConfirmingState(taskId)
}

// 进度/上传中交替显示
const progressToggle = ref({})
let progressToggleTimer = null

// 智能标题重试中
const retryingTitles = ref(new Map())

function shouldShowProgress(taskId) {
  if (!uploadingTasks[taskId] || getUploadProgress(taskId) <= 0) return false
  if (!progressToggleTimer) {
    progressToggleTimer = setInterval(() => {
      const activeIds = Object.keys(uploadingTasks)
      if (activeIds.length === 0) {
        clearInterval(progressToggleTimer)
        progressToggleTimer = null
        return
      }
      for (const tid of activeIds) {
        progressToggle.value[tid] = !progressToggle.value[tid]
      }
    }, 3000)
  }
  return progressToggle.value[taskId] || false
}

// 判断任务是否正在本地上传（有活跃的XHR）
function isUploadingLocally(taskId) {
  return isUploadingLocallyState(taskId)
}

// 两步异步上传：init + XHR 文件上传（支持 OSS 直传和传统上传两种模式，支持多文件）
async function handleUpload() {
  if (!selectedFiles.value.length) return
  if (!await requireLogin(router, '提交转写任务')) return
  if (!ensureAsrModelSelected()) return

  const files = [...selectedFiles.value]
  uploading.value = true

  try {
    // init + 分片/OSS 上传都在 composable 里；这里只管清空选择与刷新列表
    const taskIds = await uploadFiles(files, {
      asrModel: selectedAsrModel.value,
      useOss: ossAccelerated.value,
    })
    selectedFiles.value = []
    uploadRef.value?.clearFiles()
    if (taskIds.length) ElMessage.success(`已创建 ${taskIds.length} 个上传任务`)
    await loadTasks()
  } catch (e) {
    ElMessage.error(e.message || '初始化上传任务失败')
  } finally {
    uploading.value = false
  }
}

// 心跳、OSS 直传、分片上传、错误解析全部在 composables/useTaskUpload.js 里

// 取消进行中的任务（上传中/等待中）
async function handleCancelTask(taskId, status) {
  try {
    if (uploadingTasks[taskId]) {
      // 本地上传中：中止 XHR 并通知后端取消
      await cancelUpload(taskId)
    } else {
      await api.post(`/tasks/${taskId}/cancel`)
    }
    const labelMap = { uploading: '上传', pending: '任务', queued: '排队' }
    ElMessage.success(`${labelMap[status] || '任务'}已取消`)
    loadTasks()
  } catch (e) {
    ElMessage.error(e.message || '取消失败')
  }
}

// 重试失败的任务
async function handleRetryTask(taskId) {
  try {
    await api.post(`/tasks/${taskId}/retry`)
    ElMessage.success('任务已重新提交')
    notifiedFailures.delete(taskId)
    loadTasks()
  } catch (e) {
    ElMessage.error(e.message || '重试失败')
  }
}

// 重试智能标题生成
async function handleRetrySmartTitle(taskId) {
  retryingTitles.value.set(taskId, null)
  try {
    await api.post(`/tasks/${taskId}/retry-smart-title`)
    if (!retryingTitles.value.has(taskId)) return
    ElMessage.success('智能标题重新生成中，请稍候...')
    retryingTitles.value.set(taskId, setTimeout(() => retryingTitles.value.delete(taskId), 60000))
    schedulePoll()
  } catch (e) {
    ElMessage.error(e.message || '重试失败')
    retryingTitles.value.delete(taskId)
  }
}

// 切换模式
function switchMode(mode) {
  inputMode.value = mode
  if (mode === 'upload') {
    videoUrl.value = ''
  } else {
    selectedFiles.value = []
    uploadRef.value?.clearFiles()
  }
}

// URL 提交
function extractUrl(text) {
  const match = text.match(/https?:\/\/[^\s]+/)
  return match ? match[0] : text
}

async function handleUrlSubmit() {
  if (!videoUrl.value) return
  if (!await requireLogin(router, '提交转写任务')) return
  if (!ensureAsrModelSelected()) return

  const url = extractUrl(videoUrl.value.trim())

  if (!url.startsWith('http://') && !url.startsWith('https://')) {
    ElMessage.warning('请输入有效的视频网址')
    return
  }

  uploading.value = true
  try {
    const data = await api.post('/tasks/url', null, {
      params: { url, asr_model: selectedAsrModel.value },
      timeout: 30000,
    })
    ElMessage.success(data.message || '视频提取任务已创建')
    videoUrl.value = ''
    loadTasks()
  } catch (e) {
    ElMessage.error(e.message || '创建任务失败')
  } finally {
    uploading.value = false
  }
}

// 加载任务列表
async function loadTasks(options = {}) {
  const { silent = false } = options
  if (disposed || (silent && listPending)) return
  clearTimeout(pollTimer)
  const request = ++listRequest
  const page = currentPage.value
  const userNo = authState.user?.user_no
  const isCurrent = () => request === listRequest && page === currentPage.value && userNo === authState.user?.user_no
  if (!authState.user) {
    loading.value = false
    tasks.value = []
    total.value = 0
    return
  }
  listPending = true
  if (!silent) loading.value = true
  try {
    const data = await api.get('/tasks/list', {
      params: { page, page_size: pageSize },
    })
    if (!isCurrent()) return
    if (silent) {
      mergeTasks(data.items || [])
    } else {
      tasks.value = data.items || []
    }
    total.value = data.total || 0
    for (const task of tasks.value) {
      const timer = retryingTitles.value.get(task.task_id)
      if (timer && task.smart_title) {
        clearTimeout(timer)
        retryingTitles.value.delete(task.task_id)
        ElMessage.success('智能标题已生成')
      }
    }
  } catch (e) {
    if (isCurrent()) ElMessage.error('加载任务列表失败')
  } finally {
    if (isCurrent()) {
      listPending = false
      loading.value = false
      schedulePoll()
    }
  }
}

// 静默合并任务数据，避免整体替换导致表格跳动
function mergeTasks(newItems) {
  const oldMap = new Map(tasks.value.map(t => [t.task_id, t]))
  tasks.value = newItems.map(fresh => {
    const task = oldMap.get(fresh.task_id)
    if (!task) return fresh
    if (task.status !== 'failed' && fresh.status === 'failed' && fresh.error_message && !notifiedFailures.has(fresh.task_id)) {
      notifiedFailures.add(fresh.task_id)
      ElMessage.error(fresh.error_message)
    }
    return Object.assign(task, fresh)
  })
}

// 删除任务
async function handleDelete(taskId) {
  try {
    await api.delete(`/tasks/${taskId}`)
    ElMessage.success('任务已删除')
    delete uploadingTasks[taskId]
    loadTasks()
  } catch (e) {
    ElMessage.error('删除失败')
  }
}

// 标题和任务共用一个定时器。收到当前页响应之后再排下一次，慢请求不会叠加。
function schedulePoll() {
  clearTimeout(pollTimer)
  if (disposed || listPending) return
  const active = tasks.value.some(t => ['uploading', 'pending', 'queued', 'processing'].includes(t.status))
  if (!active && !retryingTitles.value.size) return
  pollTimer = setTimeout(() => loadTasks({ silent: true }), retryingTitles.value.size ? 3000 : 5000)
}

function stopPolling() {
  listRequest++
  listPending = false
  clearTimeout(pollTimer)
  for (const timer of retryingTitles.value.values()) clearTimeout(timer)
  retryingTitles.value.clear()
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

function statusLabel(status) {
  const map = {
    uploading: '上传中',
    pending: '等待中',
    queued: '排队中',
    processing: '转写中',
    completed: '已完成',
    failed: '失败',
  }
  return map[status] || status
}

function statusClass(status) {
  const map = {
    uploading: 'status-uploading',
    pending: 'status-pending',
    queued: 'status-pending',
    processing: 'status-processing',
    completed: 'status-completed',
    failed: 'status-failed',
  }
  return map[status] || 'status-pending'
}

// 页面刷新前提醒
function beforeUnloadHandler(e) {
  if (Object.keys(uploadingTasks).length > 0) {
    e.preventDefault()
    e.returnValue = '有文件正在上传中，刷新页面会取消上传，确定要刷新吗？'
    return e.returnValue
  }
}

watch(() => authState.user?.user_no, () => {
  stopPolling()
  tasks.value = []
  total.value = 0
  currentPage.value = 1
  loadTasks()
})

onMounted(() => {
  loadTasks()
  loadAsrModels()
  loadUserConfig()
  window.addEventListener('beforeunload', beforeUnloadHandler)
})

// 加载 ASR 模型列表
async function loadAsrModels() {
  try {
    const data = await api.get('/asr/models')
    asrModels.value = data || []
    // 加载用户已保存的默认模型
    if (authState.user?.default_asr_model) {
      selectedAsrModel.value = authState.user.default_asr_model
    }
  } catch (e) {
    console.error('加载 ASR 模型列表失败:', e)
  }
}

// 用户切换模型时保存到后端
async function onAsrModelChange(modelId) {
  if (!modelId) return
  if (!authState.user) return
  try {
    await api.put('/user/default-asr-model', { asr_model: modelId })
    if (authState.user) {
      authState.user.default_asr_model = modelId
    }
  } catch (e) {
    console.error('保存默认模型失败:', e)
  }
}

// 加载用户配置（OSS 加速开关等）
async function loadUserConfig() {
  if (!authState.user) return
  try {
    const config = await api.get('/user/config')
    if (config.oss_accelerated !== undefined) {
      ossAccelerated.value = config.oss_accelerated === 'true'
    }
  } catch (e) {
    console.error('加载用户配置失败:', e)
  }
}

// OSS 加速开关变化时保存
async function onOssToggleChange(val) {
  if (!authState.user) return
  try {
    await api.put('/user/config/oss_accelerated', { value: String(val) })
  } catch (e) {
    console.error('保存 OSS 加速配置失败:', e)
  }
}

// 检查是否已选择模型，未选择则弹出选择
function ensureAsrModelSelected() {
  if (selectedAsrModel.value) return true
  ElMessage.warning('请先选择ASR模型')
  nextTick(() => asrModelSelectRef.value?.toggleMenu?.())
  return false
}

onUnmounted(() => {
  disposed = true
  stopPolling()
  clearInterval(progressToggleTimer)
  // 清理所有心跳定时器
  stopAllHeartbeats()
  window.removeEventListener('beforeunload', beforeUnloadHandler)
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

/* -- ASR Model Select -- */
.asr-model-select {
  margin-left: auto;
  width: 215px;
}
.asr-model-select :deep(.el-select__placeholder) {
  color: var(--y2w-text-muted) !important;
  font-size: 12px;
}
.asr-model-select :deep(.el-select__suffix) {
  color: var(--y2w-text-muted) !important;
}
.asr-model-select :deep(.el-select__selected-item) {
  color: var(--y2w-text) !important;
  font-size: 12px;
}
.asr-model-select :deep(.el-select__caret) {
  color: var(--y2w-text-muted) !important;
}

/* -- Mode Switch -- 滑块式 */
.mode-switch {
  position: relative;
  display: inline-flex;
  gap: 0;
  background: var(--y2w-bg-2);
  padding: 3px;
  border-radius: var(--y2w-r-sm);
  margin-left: 12px;
}
.mode-slider {
  position: absolute;
  top: 3px;
  left: 3px;
  width: calc(50% - 3px);
  height: calc(100% - 6px);
  background: var(--y2w-bg-6);
  border: 1px solid var(--y2w-border-stronger);
  border-radius: 6px;
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-8),
    inset 0 -1px 0 var(--y2w-bg-3),
    0 1px 4px var(--y2w-inset-lo);
  transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 0;
  pointer-events: none;
}
.mode-btn {
  position: relative;
  z-index: 1;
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
  transition: color 0.25s var(--y2w-ease);
  line-height: 1.4;
}
.mode-btn:hover {
  color: var(--y2w-text);
}
.mode-btn.active {
  color: var(--y2w-text-h);
}

/* -- URL Input Area -- */
.url-input-area {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 4px 0 4px;
}
.url-vortex {
  position: absolute;
  z-index: 0;
  top: 16px;
  left: 50%;
  transform: translate(-50%, 0);
  animation: spinSmooth 4s linear infinite;
  filter: drop-shadow(0 0 18px var(--y2w-green-glow-strong));
  opacity: 0.35;
}
.url-input-wrapper {
  position: relative;
  z-index: 1;
  width: 100%;
}
.url-input :deep(.el-input__wrapper) {
  background: var(--y2w-panel-bg-soft) !important;
  border: 1px solid var(--y2w-glass-border) !important;
  box-shadow:
    inset 0 2px 4px var(--y2w-shadow-color),
    inset 0 -1px 0 var(--y2w-bg-5) !important;
}
.url-input :deep(.el-input__wrapper:hover),
.url-input :deep(.el-input__wrapper.is-focus) {
  border-color: var(--y2w-border-strong) !important;
  box-shadow:
    inset 0 2px 4px var(--y2w-shadow-color),
    inset 0 -1px 0 var(--y2w-bg-5) !important;
}
.url-input {
  flex: 1;
}
.url-hint {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 4px;
  width: 100%;
  font-size: 12px;
  color: var(--y2w-text-muted);
}

/* 上传中提示条 */
.upload-warn-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  margin-bottom: 12px;
  background: var(--y2w-warning-bg);
  border: 1px solid var(--y2w-warning-border);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-warning);
  font-size: 12px;
  font-weight: 500;
}

/* -- Upload Tip -- */
.upload-area { position: relative; }
.upload-tip {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 3;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  color: var(--y2w-text-muted);
  opacity: 0;
  transition: all var(--y2w-duration) var(--y2w-ease);
  border-radius: var(--y2w-r-sm);
}
.upload-area:hover .upload-tip {
  opacity: 1;
}
.upload-tip:hover {
  color: var(--y2w-green);
  background: var(--y2w-green-muted);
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
  filter: drop-shadow(0 0 18px var(--y2w-green-glow-strong));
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

/* -- OSS Acceleration Toggle -- */
.oss-accel-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0 0;
}
.oss-accel-hint {
  font-size: 12px;
  color: var(--y2w-text-muted);
  opacity: 0.5;
}

/* -- Upload Actions -- */
.upload-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-top: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--y2w-glass-border);
}

.start-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 36px;
  font-size: 14px;
  font-weight: 600;
  font-family: var(--y2w-font);
  letter-spacing: 0.06em;
  color: var(--y2w-green);
  background: var(--y2w-green-muted);
  border: 1px solid var(--y2w-green-border-strong);
  border-radius: 20px;
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 0 10px var(--y2w-green-glow), inset 0 1px 0 var(--y2w-deco-1);
  position: relative;
  overflow: hidden;
}
.start-btn::before {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(135deg, var(--y2w-grad-hi-3) 0%, transparent 50%);
  pointer-events: none;
}
.start-btn:hover:not(.is-disabled) {
  background: var(--y2w-green-surface-hover);
  border-color: var(--y2w-green-border-active);
  color: var(--y2w-text-h);
  box-shadow: 0 0 20px var(--y2w-green-glow-mid);
}
.start-btn:active:not(.is-disabled) {
  transform: translateY(0);
  box-shadow: 0 2px 12px var(--y2w-green-glow-mid), inset 0 1px 0 var(--y2w-green-glow-strong);
}
.start-btn.is-disabled {
  opacity: 0.35;
  cursor: not-allowed;
  filter: saturate(0.4);
}
.start-btn.is-loading {
  cursor: wait;
}

.start-btn-vortex {
  flex-shrink: 0;
  color: var(--y2w-green);
}
.start-btn-spin {
  flex-shrink: 0;
  color: var(--y2w-green);
  animation: spinSmooth 2s linear infinite;
}

/* -- Task List Card -- */
.task-list-card {
  overflow: hidden;
}

/* 防止 el-table fixed 列水平滚动时抖动 */
.dark-table :deep(.el-table__fixed-right) {
  transition: none !important;
}
.dark-table :deep(.el-table__fixed-right-patch) {
  transition: none !important;
}


.refresh-btn {
  margin-left: auto !important;
  font-size: 13px !important;
  background: var(--y2w-bg-5) !important;
  border: 1px solid var(--y2w-border-strong) !important;
  border-radius: var(--y2w-r-sm) !important;
  color: var(--y2w-text) !important;
  box-shadow:
    inset 0 1px 0 var(--y2w-inset-hi),
    inset 0 -1px 0 var(--y2w-bg-3),
    inset 1px 0 0 var(--y2w-bg-3),
    inset -1px 0 0 var(--y2w-bg-3),
    0 1px 3px var(--y2w-inset-lo) !important;
}
.refresh-btn:hover {
  color: var(--y2w-text-h) !important;
  border-color: var(--y2w-border-strongest) !important;
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-8),
    inset 0 -1px 0 var(--y2w-bg-5),
    inset 1px 0 0 var(--y2w-bg-5),
    inset -1px 0 0 var(--y2w-bg-5),
    0 2px 6px var(--y2w-shadow-color) !important;
}

/* -- Table Cell Styles -- */
.mono-text {
  font-family: var(--y2w-font-mono);
  font-size: 12px;
  color: var(--y2w-text);
}

.status-spin-upload::before {
  background: conic-gradient(
    from 0deg,
    transparent 0%,
    var(--y2w-green) calc(var(--progress, 0%) - 15%),
    var(--y2w-green) var(--progress, 0%),
    var(--y2w-grad-hi-4) var(--progress, 0%),
    var(--y2w-grad-hi-4) 100%
  );
  animation: spinConic 1.2s linear infinite;
}

/* -- 旋转边框状态标签 -- 毛玻璃质感（与普通badge同尺寸） */
.status-spin-wrapper {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--y2w-r-sm);
}

.status-spin-border {
  position: absolute;
  inset: 0;
  border-radius: var(--y2w-r-sm);
  overflow: hidden;
}

.status-spin-border::before {
  content: '';
  position: absolute;
  inset: -50%;
  background: conic-gradient(
    from 0deg,
    transparent 0%,
    transparent 70%,
    var(--y2w-green) 85%,
    var(--y2w-green) 95%,
    transparent 100%
  );
  animation: spinConic 1.2s linear infinite;
}

.status-spin-border::after {
  content: '';
  position: absolute;
  inset: 1px;
  border-radius: calc(var(--y2w-r-sm) - 1px);
  background: var(--y2w-panel-cool);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.status-spin-slow .status-spin-border::before {
  animation: spinConic 3s linear infinite;
}

.status-spin-border-muted::before {
  background: conic-gradient(
    from 0deg,
    transparent 0%,
    transparent 75%,
    var(--y2w-green-grad-c) 90%,
    var(--y2w-green-grad-c) 95%,
    transparent 100%
  );
}

@keyframes spinConic {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* 上传状态切换动画 */
.status-fade-enter-active,
.status-fade-leave-active {
  transition: opacity 0.3s ease;
}
.status-fade-enter-from,
.status-fade-leave-to {
  opacity: 0;
}

.status-uploading {
  color: var(--y2w-green);
}

.status-badge {
  display: inline-block;
  padding: 2px 6px;
  font-size: 11px;
  font-weight: 600;
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text-muted);
  line-height: 1.2;
  min-width: 52px;
  text-align: center;
}
.status-badge.status-uploading,
.status-badge.status-processing {
  color: var(--y2w-green);
  position: relative;
  z-index: 1;
}
.status-badge.status-pending {
  color: var(--y2w-green-text-3);
  position: relative;
  z-index: 1;
}

.status-completed {
  color: var(--y2w-text);
}
.status-failed {
  color: var(--y2w-text-muted);
}

.asr-tag {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 3px;
  font-weight: 500;
}
.asr-y2w {
  color: var(--y2w-green);
  background: var(--y2w-green-surface);
  border: 1px solid var(--y2w-green-border);
  box-shadow:
    inset 0 1px 0 var(--y2w-green-glow-mid),
    inset 0 -1px 0 var(--y2w-green-glow-faint),
    0 1px 2px var(--y2w-shadow-soft);
}
.asr-doubao {
  color: var(--y2w-warning);
  background: var(--y2w-warning-bg-soft);
  border: 1px solid var(--y2w-warning-border);
  box-shadow:
    inset 0 1px 0 var(--y2w-warning-glow-mid),
    inset 0 -1px 0 var(--y2w-warning-glow-faint),
    0 1px 2px var(--y2w-shadow-soft);
}

.error-text {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.muted-text {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.user-name-cell {
  font-size: 13px;
  color: var(--y2w-text);
  cursor: default;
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
  background: var(--y2w-info-bg);
  color: var(--y2w-text-muted);
}
.type-url {
  background: var(--y2w-info-bg);
  color: var(--y2w-text-muted);
}

/* -- Action Buttons -- */
.action-btns {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  width: 100%;
  white-space: nowrap;
}

.action-btns :deep(.action-btn) {
  flex: 0 0 auto;
  margin-left: 0 !important;
}

.dark-table :deep(.operation-column .cell) {
  padding-right: 8px;
  padding-left: 8px;
}

/* -- Pagination -- */
.pagination {
  display: flex;
  justify-content: center;
  margin-top: 10px;
  padding-top: 10px;
}

/* -- Mobile -- */
@media (max-width: 640px) {
  .card-header {
    flex-wrap: wrap;
  }
  .asr-model-select {
    flex-basis: 100%;
    margin-left: 0;
    width: 100%;
    margin-top: 4px;
  }
}
</style>

<style>
/* OSS 加速开关：复用文档集权限开关风格 */
.oss-accel-toggle .el-switch { --el-switch-width: 52px; --el-switch-height: 26px; }
.oss-accel-toggle .el-switch .el-switch__core {
  background-color: var(--y2w-bg-5) !important;
  border-color: var(--y2w-border-soft) !important;
}
.oss-accel-toggle .el-switch.is-checked .el-switch__core {
  border-color: var(--y2w-green-border-strong) !important;
  background-color: var(--y2w-green-surface-hover) !important;
}
.oss-accel-toggle .el-switch__label { color: var(--y2w-text-muted) !important; font-weight: 500; }
.oss-accel-toggle .el-switch__label.is-active { color: var(--y2w-green) !important; }

/* ASR 选框：Element Plus 2.14+ 用 el-select__wrapper 而非 el-input__wrapper */
.asr-model-select .el-select__wrapper {
  background: var(--y2w-bg-2) !important;
  box-shadow: none !important;
  border: 1px solid var(--y2w-glass-border) !important;
  border-radius: var(--y2w-r-sm) !important;
  min-height: 28px;
}
.asr-model-select .el-select__wrapper:hover {
  box-shadow: none !important;
  border-color: var(--y2w-border-strong) !important;
}
.asr-model-select.is-focused .el-select__wrapper,
.asr-model-select .el-select__wrapper.is-focused {
  box-shadow: none !important;
  border-color: var(--y2w-border-strong) !important;
}

.el-select-dropdown {
  background: var(--y2w-panel-bg) !important;
  border: 1px solid var(--y2w-border-strong) !important;
}
.el-select-dropdown__item {
  color: var(--y2w-text-w-80);
  padding: 0 12px !important;
}
.el-select-dropdown__item:hover,
.el-select-dropdown__item.hover,
.el-select-dropdown__item.is-hovering {
  background: var(--y2w-bg-6) !important;
  border-radius: 6px !important;
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-8),
    inset 0 -1px 0 var(--y2w-bg-3),
    0 0 0 1px var(--y2w-bg-8),
    0 1px 4px var(--y2w-inset-lo) !important;
}
.el-select-dropdown__item.selected {
  color: var(--y2w-green);
}

/* 表格全透明：覆盖 CSS 变量 + 直接设背景 */
.dark-table {
  --y2w-bg-card: transparent;
  --y2w-bg-elevated: transparent;
  --y2w-bg-hover: var(--y2w-bg-3);
}
.dark-table,
.dark-table .el-table,
.dark-table .el-table__inner-wrapper,
.dark-table .el-table__header-wrapper,
.dark-table .el-table__body-wrapper,
.dark-table .el-table__footer-wrapper,
.dark-table .el-table__body,
.dark-table .el-table__header,
.dark-table .el-table__empty-block {
  background: transparent !important;
}
.dark-table .el-table tr {
  background: transparent !important;
}
.dark-table th.el-table__cell {
  background: transparent !important;
}
.dark-table .el-table__fixed-right th.el-table__cell,
.dark-table .el-table__fixed th.el-table__cell,
.dark-table th.el-table-fixed-column--right,
.dark-table th.el-table-fixed-column--left {
  background: var(--y2w-panel-bg-solid) !important;
  box-shadow: inset 1px 0 0 var(--y2w-bg-5) !important;
}
.dark-table .el-table--striped .el-table__body tr.el-table__row--striped td.el-table__cell,
.dark-table .el-table--striped .el-table__body tr.el-table__row--striped {
  background: transparent !important;
}
.dark-table .el-table__body tr:hover > td.el-table__cell {
  background: var(--y2w-bg-3) !important;
}
.dark-table .el-table td.el-table-fixed-column--right,
.dark-table .el-table td.el-table-fixed-column--left,
.dark-table .el-table__fixed-right td.el-table__cell,
.dark-table .el-table__fixed td.el-table__cell {
  background: var(--y2w-panel-bg) !important;
  box-shadow: inset 1px 0 0 var(--y2w-bg-5) !important;
}
.dark-table .el-table--striped .el-table__body tr.el-table__row--striped td.el-table-fixed-column--right,
.dark-table .el-table--striped .el-table__body tr.el-table__row--striped td.el-table-fixed-column--left,
.dark-table .el-table--striped .el-table__fixed-right tr.el-table__row--striped td.el-table__cell,
.dark-table .el-table--striped .el-table__fixed tr.el-table__row--striped td.el-table__cell {
  background: var(--y2w-panel-bg) !important;
}
.dark-table .el-table__body tr:hover td.el-table-fixed-column--right,
.dark-table .el-table__body tr:hover td.el-table-fixed-column--left,
.dark-table .el-table__fixed-right tr:hover > td.el-table__cell,
.dark-table .el-table__fixed tr:hover > td.el-table__cell {
  background: var(--y2w-panel-bg-opaque) !important;
}
.dark-table .el-table th.el-table-fixed-column--right,
.dark-table .el-table th.el-table-fixed-column--left,
.dark-table .el-table__fixed-right th.el-table__cell,
.dark-table .el-table__fixed th.el-table__cell {
  background: var(--y2w-panel-bg) !important;
  box-shadow: inset 1px 0 0 var(--y2w-bg-5) !important;
}
.dark-table .el-table__fixed-right-patch {
  background: transparent !important;
}
</style>
