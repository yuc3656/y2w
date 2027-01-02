<template>
  <div class="home-view">
    <header class="river-hero">
      <div class="gold-dust" aria-hidden="true">
        <i v-for="i in 23" :key="i" :style="{ left: (i * 31 % 97) + '%', top: (i * 47 % 79 + 12) + '%', animationDelay: -i * 1.21 + 's' }"></i>
      </div>
      <div class="river-copy">
        <p class="chapter">
          <span class="signal" aria-hidden="true"><i v-for="(h, i) in [5,11,19,9,15,8,4]" :key="i" :style="{ height: h + 'px', animationDelay: -i * .22 + 's' }"></i></span>
          音视频转文字
        </p>
        <h1>让声音<em>落笔成文</em></h1>
        <p class="river-sub">从录音到逐字稿、字幕和笔记，<span>留住每一段思考。</span></p>
      </div>
    </header>
    <section class="composer anim-fade-up" aria-label="新建转写">
      <header>
        <nav class="ink-tabs" aria-label="转写方式">
          <button v-for="m in modeOptions" :key="m.value" class="mode-btn" :aria-pressed="inputMode === m.value"
            @click="switchMode(m.value)" :disabled="uploading">
            <el-icon><component :is="m.icon" /></el-icon>{{ m.label }}
          </button>
        </nav>
        <el-select ref="asrModelSelectRef" v-model="selectedAsrModel" class="engine"
          aria-label="语音识别引擎" placeholder="选择识别引擎" @change="onAsrModelChange">
          <template #prefix><el-icon><SetUp /></el-icon></template>
          <el-option v-for="model in asrModels" :key="model.id" :label="model.name" :value="model.id" />
        </el-select>
      </header>
      <div class="compose-line">
        <label v-if="inputMode === 'url'" class="url-input">
          <svg class="link-mark" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true">
            <path d="M10 6H8a6 6 0 0 0 0 12h2m4-12h2a6 6 0 1 1 0 12h-2M7.5 12h9" />
          </svg>
          <input ref="urlField" v-model="videoUrl" type="text" inputmode="url" autocomplete="off" aria-label="视频链接或分享文案"
            placeholder="粘贴 B 站视频链接或分享文案" @keyup.enter="handleUrlSubmit" />
          <button v-if="canPaste && !videoUrl" class="paste-link" @click.prevent="pasteLink">粘贴</button>
          <button v-if="videoUrl" aria-label="清空链接" @click="videoUrl = ''"><el-icon><Close /></el-icon></button>
        </label>
        <el-upload v-show="inputMode === 'upload'" ref="uploadRef" class="upload-area" drag multiple
          :auto-upload="false" :limit="3" :on-change="handleFileChange" :on-remove="handleFileRemove"
          :on-exceed="handleExceed" accept=".mp4,.avi,.mkv,.mov,.mp3,.wav,.flac,.m4a">
          <el-icon><Upload /></el-icon>拖入音视频文件，或 <strong>点击选择</strong>
          <small>MP4、AVI、MKV、MOV、MP3、WAV、FLAC、M4A · 最多 3 个</small>
        </el-upload>
        <button class="start-btn" :disabled="uploading" @click="inputMode === 'upload' ? handleUpload() : handleUrlSubmit()">
          <svg width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M2 10v4m5-8v12m5-16v20m5-14v8m5-6v4"/>
          </svg>
          {{ uploading ? (inputMode === 'upload' ? '上传中…' : '处理中…') : '开始转写' }}
        </button>
      </div>
      <footer v-if="inputMode === 'url'">
        <span>支持 bilibili.com 和 b23.tv 短链接</span>
        <span class="enter-tip">按 Enter 提交 ↵</span>
      </footer>
      <footer v-else class="oss-accel-toggle">
        <el-switch v-model="ossAccelerated" aria-label="云端直传加速" @change="onOssToggleChange" />
        <span>云端直传加速</span>
        <a href="https://snapany.com/zh" target="_blank" rel="noopener noreferrer">视频提取工具 ↗</a>
      </footer>
    </section>

    <section v-if="authState.user" class="jobs" aria-labelledby="jobs-title" :aria-busy="loading">
      <header class="section-heading">
        <h2 id="jobs-title">转写任务 <small>{{ total }}</small></h2>
        <button type="button" class="quiet-action task-columns" :aria-pressed="expanded" @click="expanded = !expanded">
          <el-icon><Operation /></el-icon>{{ expanded ? '精简' : '详细' }}
        </button>
        <button class="quiet-action refresh-btn" @click="loadTasks()" :disabled="loading"><el-icon :class="{ rotating: loading }"><Refresh /></el-icon>刷新</button>
      </header>
      <p v-if="Object.keys(uploadingTasks).length" class="job-message" role="status">正在上传，请保持页面打开。</p>
      <p v-else-if="tasks.some(canResume)" class="job-message" role="status">云端上传已中断？请在任务超时前点「续传」，重新选择原文件。</p>
      <div v-if="!tasks.length" class="empty-jobs">
        <el-icon><Headset /></el-icon>{{ loading ? '正在获取转写任务…' : '提交第一段音视频后，就能在这里查看进度和阅读文稿。' }}
      </div>
      <article v-for="row in tasks" :key="row.task_id" class="job">
        <div class="job-source"><el-icon><component :is="row.task_type === 'url' ? VideoPlay : Headset" /></el-icon></div>
        <div class="job-copy">
          <router-link v-if="['completed','failed'].includes(row.status)" class="smart-title"
            :to="'/task/' + row.task_id" :title="row.smart_title || row.original_filename">{{ row.smart_title || row.original_filename }}</router-link>
          <span v-else class="smart-title">{{ row.smart_title || row.original_filename }}</span>
          <div class="job-byline">
            <span v-if="isAdmin() && row.user_display_name" :title="'用户号 ' + row.user_no">{{ row.user_display_name }}</span>
            <time>{{ formatTime(row.created_at) }}</time>
            <span v-if="uploadingTasks[row.task_id]?.detail">{{ uploadingTasks[row.task_id].detail }}</span>
            <span v-if="row.duration">{{ formatDuration(row.duration) }}</span>
            <span>{{ row.asr_model === 'sensevoice' ? 'Y2W' : '豆包' }}</span>
            <button v-if="!row.smart_title && row.status === 'completed'" class="quiet-action action-btn-retry"
              :disabled="retryingTitles.has(row.task_id)" @click="handleRetrySmartTitle(row.task_id)">
              {{ retryingTitles.has(row.task_id) ? '生成中…' : '重试智能标题' }}
            </button>
          </div>
        </div>
        <span class="job-state" :data-status="row.status" :title="row.error_message || ''">
          {{ row.status === 'uploading' && isUploadConfirmingState(row.task_id) ? '确认中' : statusLabel(row.status) }}
          <template v-if="row.status === 'uploading' && isUploadingLocallyState(row.task_id)">{{ progressOf(row.task_id) }}%</template>
        </span>
        <div class="job-actions">
          <button v-if="canResume(row)" @click="chooseResume(row)">续传</button>
          <button v-if="['completed','failed'].includes(row.status)" @click="router.push('/task/' + row.task_id)">查看 <el-icon><Right /></el-icon></button>
          <button v-if="['uploading','pending','queued'].includes(row.status)" @click="handleCancelTask(row.task_id, row.status)">取消</button>
          <button v-if="row.status === 'failed'" @click="handleRetryTask(row.task_id)">重试</button>
          <button v-if="row.status === 'failed' && row.user_no === authState.user?.user_no"
            @click="router.push({ path: '/feedback', query: { new: '1', task_id: row.task_id } })">反馈</button>
          <el-popconfirm title="确定要删除此任务吗？" @confirm="handleDelete(row.task_id)">
            <template #reference>
              <button class="delete-job" title="删除" aria-label="删除任务"><el-icon><Delete /></el-icon></button>
            </template>
          </el-popconfirm>
        </div>
        <dl v-if="expanded" class="job-detail">
          <div><dt>任务ID</dt><dd>{{ row.task_id }}</dd></div>
          <div><dt>来源</dt><dd>{{ row.task_type === 'url' ? '网址' : '上传' }} · {{ row.original_filename }}</dd></div>
          <div><dt>文件大小</dt><dd>{{ formatFileSize(row.file_size) }}</dd></div>
          <div v-if="row.error_message"><dt>错误信息</dt><dd>{{ row.error_message }}</dd></div>
        </dl>
      </article>
      <el-pagination v-if="total > pageSize" layout="prev, pager, next" :pager-count="5" :total="total" :page-size="pageSize"
        v-model:current-page="currentPage" @current-change="loadTasks" />
    </section>
    <SharedShelf />
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Link, Upload, SetUp, Operation, Headset, VideoPlay, Refresh, Close, Right, Delete } from '@element-plus/icons-vue'
import api from '../utils/api.js'
import { isAdmin, authState, requireLogin } from '../utils/auth'
import SharedShelf from '../components/SharedShelf.vue'
import { useTaskList } from '../composables/useTaskList'
import { readUserConfig, saveSetting } from '../utils/userConfig'
import { useTaskUpload } from '../composables/useTaskUpload'

const canPaste = !!navigator.clipboard?.readText
const urlField = ref(null)
async function pasteLink() {
  urlField.value?.focus()
  try {
    const link = (await navigator.clipboard.readText()).trim()
    if (link && !videoUrl.value && inputMode.value === 'url') videoUrl.value = link
    if (!link) ElMessage.info('剪贴板里还没有文字')
  } catch {
    ElMessage.info('请在输入框内手动粘贴链接')
  }
}

const router = useRouter()
const uploadRef = ref(null)
const selectedFiles = ref([])
const uploading = ref(false)
const { loading, tasks, total, currentPage, pageSize, retryingTitles, loadTasks, handleRetryTask, handleRetrySmartTitle } = useTaskList()

const expanded = ref(false)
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
  resumeUpload,
  detachUpload,
  cancelUpload,
  progressOf,
  isConfirming: isUploadConfirmingState,
  isUploadingLocally: isUploadingLocallyState,
  stopAllHeartbeats,
} = useTaskUpload({
  onSettled: () => loadTasks(),
})

const modeOptions = [
  { value: 'url', label: '网址提取', icon: Link },
  { value: 'upload', label: '上传文件', icon: Upload },
]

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

// 两步异步上传：init + XHR 文件上传（支持 OSS 直传和传统上传两种模式，支持多文件）
async function handleUpload() {
  if (!selectedFiles.value.length) return ElMessage.info('请先选择音视频文件')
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

function canResume(row) {
  return row.oss_resumable && row.status === 'uploading' &&
    row.user_no === authState.user?.user_no && !uploadingTasks[row.task_id]
}

function chooseResume(row) {
  const input = document.createElement('input')
  input.type = 'file'
  input.onchange = () => {
    if (input.files?.length && canResume(row)) resumeUpload(row, input.files[0])
  }
  input.click()
}

function stopParts() {
  for (const [id, state] of Object.entries(uploadingTasks)) {
    if (state.controller) detachUpload(id)
  }
}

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

// 切换模式
function switchMode(mode) {
  if (!uploading.value) inputMode.value = mode
}

// URL 提交
function extractUrl(text) {
  const match = text.match(/https?:\/\/[^\s]+/)
  return match ? match[0] : text
}

async function handleUrlSubmit() {
  if (uploading.value) return
  if (!videoUrl.value.trim()) return ElMessage.info('请先粘贴视频链接或分享文案')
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

// 删除任务
async function handleDelete(taskId) {
  try {
    await api.delete(`/tasks/${taskId}`)
    ElMessage.success('任务已删除')
    detachUpload(taskId)
    loadTasks()
  } catch (e) {
    ElMessage.error('删除失败')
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
  return new Date(isoStr).toLocaleString('zh-CN', { year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit' })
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

function beforeUnloadHandler(e) {
  if (Object.keys(uploadingTasks).length > 0) {
    e.preventDefault()
    e.returnValue = '有文件正在上传中，确定要离开吗？'
    return e.returnValue
  }
}

watch(() => authState.user?.user_no, () => {
  stopParts()
  ossAccelerated.value = false
  selectedAsrModel.value = authState.user?.default_asr_model || null
  loadUserConfig()
}, { immediate: true })

onMounted(() => {
  loadAsrModels()
  window.addEventListener('beforeunload', beforeUnloadHandler)
})

// 加载 ASR 模型列表
async function loadAsrModels() {
  try {
    const data = await api.get('/asr/models')
    asrModels.value = data || []
  } catch (e) {
    console.error('加载 ASR 模型列表失败:', e)
  }
}

// 用户切换模型时保存到后端
async function onAsrModelChange(modelId) {
  if (!modelId) return
  const user = authState.user
  if (!user) return
  try {
    await api.put('/user/default-asr-model', { asr_model: modelId })
    if (authState.user === user && selectedAsrModel.value === modelId) {
      user.default_asr_model = modelId
    }
  } catch (e) {
    console.error('保存默认模型失败:', e)
  }
}

// 加载用户配置（OSS 加速开关等）
async function loadUserConfig() {
  if (!authState.user) return
  try {
    const config = await readUserConfig()
    if (config?.oss_accelerated !== undefined) {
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
    await saveSetting('oss_accelerated', String(val))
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
  stopParts()
  // 清理所有心跳定时器
  stopAllHeartbeats()
  window.removeEventListener('beforeunload', beforeUnloadHandler)
})
</script>
