<template>
  <div class="feedback-view">
    <div class="landscape-portrait-tip" role="dialog" aria-modal="true" aria-live="assertive">
      <div class="landscape-portrait-tip-icon" aria-hidden="true">↻</div>
      <h2>请使用竖屏浏览</h2>
      <p>反馈对话和输入框在竖屏下显示更完整，请将手机旋转为竖屏后继续。</p>
    </div>
    <div class="feedback-page-head anim-fade-up">
      <div>
        <h1>反馈中心</h1>
        <p>{{ isStaff ? '查看并回复用户反馈' : '提交问题，持续查看管理员回复' }}</p>
      </div>
      <div class="head-actions">
        <el-button class="create-btn feedback-large-btn" @click="contactVisible = true"><el-icon :size="16"><ChatLineRound /></el-icon>联系管理员</el-button>
        <el-button class="create-btn feedback-large-btn" @click="openCreate"><el-icon :size="16"><Plus /></el-icon>新建反馈</el-button>
      </div>
    </div>

    <div class="feedback-shell" :class="{ 'mobile-detail': !!selected }">
      <aside class="feedback-sidebar">
        <div class="feedback-filters">
          <el-input v-if="isStaff" v-model="filters.keyword" clearable placeholder="编号、标题、任务或用户号" @keyup.enter="applyFilters">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <div class="filter-row">
            <el-select v-model="filters.status" placeholder="全部状态" clearable @change="applyFilters">
              <el-option v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
            <el-select v-model="filters.category" placeholder="全部分类" clearable @change="applyFilters">
              <el-option v-for="item in categoryOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </div>
        </div>

        <div class="feedback-list" v-loading="listLoading">
          <button
            v-for="item in feedbacks"
            :key="item.feedback_no"
            class="feedback-list-item"
            :class="{ active: selected?.feedback_no === item.feedback_no }"
            @click="selectFeedback(item)"
          >
            <div class="list-item-top">
              <span class="feedback-number">{{ item.feedback_no }}</span>
              <span class="status-pill" :class="statusClass(item.status)">{{ statusLabel(item.status) }}</span>
            </div>
            <strong>{{ item.title }}</strong>
            <div class="list-meta">
              <span>{{ categoryLabel(item.category) }}</span>
              <span v-if="isStaff">用户 {{ item.user_no }}</span>
              <span>{{ formatRelative(item.last_message_at) }}</span>
            </div>
            <span v-if="item.unread_count" class="unread-badge">{{ item.unread_count > 99 ? '99+' : item.unread_count }}</span>
          </button>
          <p v-if="!listLoading && !feedbacks.length" class="inbox-empty">暂无反馈记录</p>
        </div>

        <el-pagination
          v-if="total > pageSize"
          class="feedback-pagination"
          small
          layout="prev, pager, next"
          :total="total"
          :page-size="pageSize"
          v-model:current-page="page"
          @current-change="loadFeedbacks"
        />
      </aside>

      <section class="conversation-panel">
        <template v-if="selected">
          <div class="conversation-head">
            <button class="mobile-back" @click="selected = null"><el-icon><ArrowLeft /></el-icon></button>
            <div class="conversation-title">
              <div class="conversation-title-line">
                <h2>{{ selected.title }}</h2>
                <span class="status-pill" :class="statusClass(selected.status)">{{ statusLabel(selected.status) }}</span>
              </div>
              <p>
                {{ selected.feedback_no }} · {{ categoryLabel(selected.category) }}
                <template v-if="isStaff"> · {{ selected.user_display_name || `用户 ${selected.user_no}` }}</template>
              </p>
            </div>
            <el-select v-if="isStaff" v-model="selected.status" class="status-select" @change="changeStatus">
              <el-option v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </div>

          <div v-if="selected.task_snapshot" class="task-context">
            <div><span>关联任务</span><strong>{{ selected.task_snapshot.title }}</strong></div>
            <div class="task-context-meta">
              <code>{{ selected.task_snapshot.task_id }}</code>
              <span>{{ taskStatusLabel(selected.task_snapshot.status) }}</span>
              <span>{{ selected.task_snapshot.asr_model || '-' }}</span>
            </div>
            <p v-if="selected.task_snapshot.error_message">{{ selected.task_snapshot.error_message }}</p>
          </div>

          <div ref="messageContainer" class="message-list" v-loading="detailLoading">
            <div
              v-for="message in messages"
              :key="message.id"
              class="message-row"
              :class="message.sender_type === 'ADMIN' ? 'message-admin' : 'message-user'"
            >
              <div class="message-identity">{{ message.sender_type === 'ADMIN' ? 'Y2W 管理员' : (isStaff ? `用户 ${selected.user_no}` : '我') }}</div>
              <div class="message-bubble">
                <p>{{ message.content }}</p>
                <div v-if="message.attachments?.length" class="message-images">
                  <a v-for="image in message.attachments" :key="image.id" :href="image.url" target="_blank" rel="noopener">
                    <img :src="image.url" :alt="image.filename" loading="lazy" />
                  </a>
                </div>
                <time>{{ formatTime(message.created_at) }}</time>
              </div>
            </div>
            <el-empty v-if="!detailLoading && !messages.length" description="暂无消息" :image-size="64" />
          </div>

          <div class="reply-box">
            <div v-if="selected.status === 'RESOLVED' && !isStaff" class="resolved-tip">继续回复会重新打开此反馈</div>
            <el-input v-model="replyContent" type="textarea" :rows="2" maxlength="5000" show-word-limit placeholder="输入回复内容…" @keydown="handleReplyKeydown" />
            <div v-if="replyFiles.length" class="selected-files">
              <span v-for="(file, index) in replyFiles" :key="`${file.name}-${index}`">{{ file.name }}<button @click="replyFiles.splice(index, 1)">×</button></span>
            </div>
            <div class="reply-actions">
              <div class="reply-action-hints">
                <label class="file-picker"><el-icon><Picture /></el-icon>添加截图<input type="file" accept="image/jpeg,image/png,image/webp" multiple @change="handleFileSelect('reply', $event)" /></label>
                <span class="reply-shortcuts">Enter 发送 · Alt+Enter 换行</span>
              </div>
              <el-button class="primary-action" :loading="replying" @click="sendReply">发送回复</el-button>
            </div>
          </div>
        </template>
        <div v-else class="conversation-empty">
          <el-icon :size="46"><ChatDotRound /></el-icon>
          <h2>{{ feedbacks.length ? '选择一条反馈' : '有什么想法？' }}</h2>
          <p>{{ feedbacks.length ? '从左侧选择对话，查看回复。' : '提交遇到的问题或建议，回复会保存在这里。' }}</p>
        </div>
      </section>
    </div>

    <el-dialog v-model="createVisible" title="新建反馈" width="620px" class="feedback-dialog" :close-on-click-modal="false" :show-close="false" :lock-scroll="false">
      <el-form label-position="top" class="feedback-create-form">
        <div class="form-grid">
          <el-form-item label="反馈分类" required>
            <el-select v-model="createForm.category" style="width: 100%">
              <el-option v-for="item in categoryOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="关联任务（可选）">
            <el-select v-model="createForm.related_task_id" filterable clearable style="width: 100%" placeholder="选择最近任务">
              <el-option v-for="task in myTasks" :key="task.task_id" :label="`${taskStatusLabel(task.status)} · ${task.title}`" :value="task.task_id" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="标题" required>
          <el-input v-model="createForm.title" maxlength="100" show-word-limit placeholder="简要描述问题" />
        </el-form-item>
        <el-form-item label="问题描述" required>
          <el-input v-model="createForm.content" type="textarea" :rows="7" maxlength="5000" show-word-limit placeholder="请描述发生了什么、期望结果和实际结果" />
        </el-form-item>
        <el-form-item label="截图（可选）">
          <label class="upload-zone">
            <el-icon :size="24"><UploadFilled /></el-icon>
            <span>选择 JPEG、PNG 或 WebP，最多 {{ feedbackConfig.max_attachments }} 张</span>
            <input type="file" accept="image/jpeg,image/png,image/webp" multiple @change="handleFileSelect('create', $event)" />
          </label>
          <div v-if="createFiles.length" class="selected-files create-selected-files">
            <span v-for="(file, index) in createFiles" :key="`${file.name}-${index}`">{{ file.name }}<button @click.prevent="createFiles.splice(index, 1)">×</button></span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button class="action-btn action-btn-cancel" @click="createVisible = false">取消</el-button>
        <el-button class="action-btn" :loading="creating" @click="submitFeedback">提交反馈</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="contactVisible" title="联系 Y2W 管理员" width="440px" class="feedback-dialog" :show-close="false" :lock-scroll="false">
      <div class="contact-dialog-body">
        <div class="wechat-qr-wrap">
          <img src="/wechat-qr.jpg" class="wechat-qr-image" alt="Y2W 管理员微信二维码" />
        </div>
        <div v-if="feedbackConfig.admin_wechat" class="contact-card">
          <span>微信号</span>
          <strong>{{ feedbackConfig.admin_wechat }}</strong>
          <el-button class="action-btn feedback-large-btn" @click="copyWechat">复制微信号</el-button>
        </div>
        <el-empty v-else description="暂未配置联系方式，请使用站内反馈" :image-size="64" />
        <p class="contact-tip">添加好友时请备注：Y2W + 用户编号（{{ authState.user?.user_no }}）。涉及任务问题建议优先提交站内反馈，系统会自动附带任务信息。</p>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ChatLineRound, Plus, Search, ArrowLeft, Picture, ChatDotRound, UploadFilled } from '@element-plus/icons-vue'
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../utils/api'
import { authState } from '../utils/auth'

const route = useRoute()
const router = useRouter()
const isStaff = computed(() => ['admin', 'top'].includes(authState.user?.user_type))
const feedbacks = ref([])
const selected = ref(null)
const messages = ref([])
const listLoading = ref(false)
const detailLoading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = 20
const filters = reactive({ status: '', category: '', keyword: '' })
const messageContainer = ref(null)
const lastMessageId = ref(0)
const replyContent = ref('')
const replyFiles = ref([])
const replying = ref(false)
const createVisible = ref(false)
const contactVisible = ref(false)
const creating = ref(false)
const createFiles = ref([])
const myTasks = ref([])
const feedbackConfig = reactive({ admin_wechat: '', max_attachments: 3, max_attachment_mb: 5 })
const createForm = reactive({ category: 'bug', title: '', content: '', related_task_id: '' })
let messageTimer = null
let listTimer = null

const categoryOptions = [
  { value: 'task_failure', label: '任务失败' },
  { value: 'bug', label: '功能异常/Bug' },
  { value: 'suggestion', label: '功能建议' },
  { value: 'question', label: '使用咨询' },
  { value: 'other', label: '其他' },
]
const statusOptions = [
  { value: 'WAITING_ADMIN', label: '待管理员回复' },
  { value: 'WAITING_USER', label: isStaff.value ? '待用户回复' : '待我回复' },
  { value: 'RESOLVED', label: '已解决' },
]

function categoryLabel(value) { return categoryOptions.find(item => item.value === value)?.label || value }
function statusLabel(value) { return statusOptions.find(item => item.value === value)?.label || value }
function statusClass(value) { return `status-${String(value || '').toLowerCase()}` }
function taskStatusLabel(value) { return ({ uploading: '上传中', pending: '等待中', queued: '排队中', processing: '处理中', completed: '已完成', failed: '失败' })[value] || value || '-' }
function formatTime(value) { return value ? new Date(value).toLocaleString('zh-CN') : '-' }
function formatRelative(value) {
  if (!value) return '-'
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 1000))
  if (seconds < 60) return '刚刚'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}分钟前`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}小时前`
  return new Date(value).toLocaleDateString('zh-CN')
}

async function loadConfig() {
  try { Object.assign(feedbackConfig, await api.get('/feedback/config')) } catch (error) { console.error(error) }
}

async function loadMyTasks() {
  try { myTasks.value = (await api.get('/feedback/my-tasks')).items || [] } catch (error) { console.error(error) }
}

async function loadFeedbacks() {
  listLoading.value = true
  try {
    const data = await api.get('/feedback', { params: { page: page.value, page_size: pageSize, status: filters.status || undefined, category: filters.category || undefined, keyword: filters.keyword.trim() || undefined } })
    feedbacks.value = data.items || []
    total.value = data.total || 0
    if (selected.value) {
      const fresh = feedbacks.value.find(item => item.feedback_no === selected.value.feedback_no)
      if (fresh) selected.value = { ...selected.value, ...fresh }
    }
  } catch (error) {
    ElMessage.error(error.message || '反馈列表加载失败')
  } finally {
    listLoading.value = false
  }
}

function applyFilters() { page.value = 1; loadFeedbacks() }

async function selectFeedback(item) {
  selected.value = { ...item }
  messages.value = []
  lastMessageId.value = 0
  detailLoading.value = true
  try {
    selected.value = await api.get(`/feedback/${item.feedback_no}`)
    await loadMessages(true)
  } catch (error) {
    ElMessage.error(error.message || '反馈详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

async function loadMessages(forceBottom = false) {
  if (!selected.value || document.visibilityState === 'hidden') return
  const currentNo = selected.value.feedback_no
  const container = messageContainer.value
  const nearBottom = !container || container.scrollHeight - container.scrollTop - container.clientHeight < 100
  try {
    const data = await api.get(`/feedback/${currentNo}/messages`, { params: { after_id: lastMessageId.value } })
    if (selected.value?.feedback_no !== currentNo) return
    if (data.items?.length) {
      const existing = new Set(messages.value.map(item => item.id))
      messages.value.push(...data.items.filter(item => !existing.has(item.id)))
      lastMessageId.value = data.last_id
      await api.put(`/feedback/${currentNo}/read`, { last_read_message_id: data.last_id })
      selected.value.unread_count = 0
      const listItem = feedbacks.value.find(item => item.feedback_no === currentNo)
      if (listItem) listItem.unread_count = 0
      window.dispatchEvent(new CustomEvent('feedback:read'))
      if (forceBottom || nearBottom) await nextTick(() => { if (messageContainer.value) messageContainer.value.scrollTop = messageContainer.value.scrollHeight })
    }
  } catch (error) {
    if (forceBottom) ElMessage.error(error.message || '消息加载失败')
  }
}

function validateFiles(files) {
  const allowed = ['image/jpeg', 'image/png', 'image/webp']
  const result = []
  for (const file of files) {
    if (!allowed.includes(file.type)) { ElMessage.warning(`${file.name} 不是支持的图片格式`); continue }
    if (file.size > feedbackConfig.max_attachment_mb * 1024 * 1024) { ElMessage.warning(`${file.name} 超过大小限制`); continue }
    result.push(file)
  }
  return result
}

function handleFileSelect(target, event) {
  const incoming = validateFiles(Array.from(event.target.files || []))
  const holder = target === 'create' ? createFiles : replyFiles
  const combined = [...holder.value, ...incoming]
  holder.value = combined.slice(0, feedbackConfig.max_attachments)
  if (combined.length > feedbackConfig.max_attachments) ElMessage.warning(`最多选择 ${feedbackConfig.max_attachments} 张截图`)
  event.target.value = ''
}

async function sendReply() {
  const content = replyContent.value.trim()
  if (!content) { ElMessage.warning('请输入回复内容'); return }
  replying.value = true
  try {
    const form = new FormData()
    form.append('content', content)
    replyFiles.value.forEach(file => form.append('files', file))
    const message = await api.post(`/feedback/${selected.value.feedback_no}/messages`, form)
    if (!messages.value.some(item => item.id === message.id)) messages.value.push(message)
    lastMessageId.value = Math.max(lastMessageId.value, message.id)
    replyContent.value = ''
    replyFiles.value = []
    selected.value.status = message.sender_type === 'ADMIN' ? 'WAITING_USER' : 'WAITING_ADMIN'
    await nextTick(() => { if (messageContainer.value) messageContainer.value.scrollTop = messageContainer.value.scrollHeight })
    loadFeedbacks()
    window.dispatchEvent(new CustomEvent('feedback:read'))
  } catch (error) {
    ElMessage.error(error.message || '回复发送失败')
  } finally {
    replying.value = false
  }
}

function handleReplyKeydown(event) {
  if (event.key !== 'Enter' || event.altKey || event.isComposing) return
  event.preventDefault()
  sendReply()
}

function openCreate() {
  createForm.category = route.query.task_id ? 'task_failure' : 'bug'
  createForm.related_task_id = route.query.task_id || ''
  const task = myTasks.value.find(item => item.task_id === createForm.related_task_id)
  createForm.title = task ? `转写任务失败：${task.title}` : ''
  createForm.content = ''
  createFiles.value = []
  createVisible.value = true
}

async function submitFeedback() {
  if (createForm.title.trim().length < 2) { ElMessage.warning('请输入至少 2 个字的标题'); return }
  if (createForm.content.trim().length < 2) { ElMessage.warning('请详细描述问题'); return }
  creating.value = true
  try {
    const form = new FormData()
    form.append('category', createForm.category)
    form.append('title', createForm.title.trim())
    form.append('content', createForm.content.trim())
    if (createForm.related_task_id) form.append('related_task_id', createForm.related_task_id)
    createFiles.value.forEach(file => form.append('files', file))
    const created = await api.post('/feedback', form)
    createVisible.value = false
    ElMessage.success('反馈已提交，管理员回复后会在页眉提示')
    await loadFeedbacks()
    await selectFeedback(created)
    router.replace('/feedback')
    window.dispatchEvent(new CustomEvent('feedback:read'))
  } catch (error) {
    ElMessage.error(error.message || '反馈提交失败')
  } finally {
    creating.value = false
  }
}

async function changeStatus(value) {
  try {
    const updated = await api.patch(`/feedback/${selected.value.feedback_no}/status`, { status: value })
    selected.value = { ...selected.value, ...updated }
    ElMessage.success('状态已更新')
    loadFeedbacks()
  } catch (error) {
    ElMessage.error(error.message || '状态更新失败')
    selectFeedback(selected.value)
  }
}

async function copyWechat() {
  try { await navigator.clipboard.writeText(feedbackConfig.admin_wechat); ElMessage.success('微信号已复制') }
  catch { ElMessage.warning('复制失败，请手动复制') }
}

function onVisibilityChange() { if (document.visibilityState === 'visible') { loadFeedbacks(); loadMessages() } }

onMounted(async () => {
  await Promise.all([loadConfig(), loadMyTasks(), loadFeedbacks()])
  const requestedNo = route.query.feedback_no
  const initial = requestedNo ? feedbacks.value.find(item => item.feedback_no === requestedNo) : null
  if (initial) await selectFeedback(initial)
  if (route.query.new === '1' || route.query.task_id) openCreate()
  messageTimer = setInterval(loadMessages, 3000)
  listTimer = setInterval(loadFeedbacks, 30000)
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  clearInterval(messageTimer)
  clearInterval(listTimer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<style scoped>
.inbox-empty { padding:28px 16px; text-align:center; font-size:14px; color:var(--y2w-text-muted) }
.feedback-view { min-height: calc(100vh - 110px); }
.landscape-portrait-tip { display: none; }
.feedback-page-head { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 16px; }
.feedback-page-head h1 { color: var(--y2w-text-h); font-size: 22px; line-height: 1.2; }
.feedback-page-head p { color: var(--y2w-text-muted); margin-top: 4px; font-size: 13px; }
.head-actions { display: flex; gap: 8px; }
.feedback-large-btn {
  min-height: 32px !important;
  padding: 7px 14px !important;
  font-size: 14px !important;
}
.create-btn {
  background: var(--y2w-bg-5) !important;
  border: 1px solid var(--y2w-border-strong) !important;
  color: var(--y2w-text) !important;
  font-weight: 600;
  border-radius: var(--y2w-r-sm) !important;
  box-shadow:
    inset 0 1px 0 var(--y2w-inset-hi),
    inset 0 -1px 0 var(--y2w-bg-3),
    inset 1px 0 0 var(--y2w-bg-3),
    inset -1px 0 0 var(--y2w-bg-3),
    0 1px 3px var(--y2w-inset-lo) !important;
}
.el-button.create-btn:hover {
  background: var(--y2w-bg-7) !important;
  border-color: var(--y2w-border-strongest) !important;
  color: var(--y2w-text-h) !important;
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-8),
    inset 0 -1px 0 var(--y2w-bg-5),
    inset 1px 0 0 var(--y2w-bg-5),
    inset -1px 0 0 var(--y2w-bg-5),
    0 2px 6px var(--y2w-shadow-color) !important;
}
.primary-action { color: var(--y2w-on-green) !important; background: var(--y2w-green) !important; border-color: var(--y2w-green) !important; font-weight: 600; }
.primary-action:hover { background: var(--y2w-green-light) !important; border-color: var(--y2w-green-light) !important; }
.feedback-shell { min-height: 0; height: calc(100svh - 150px); display: grid; grid-template-columns: 350px minmax(0, 1fr); border: 1px solid var(--y2w-border-soft); border-radius: var(--y2w-r-lg); overflow: hidden; background: var(--y2w-surface-4); box-shadow: var(--y2w-shadow-md), inset 0 1px var(--y2w-bg-4); }
.feedback-sidebar { min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; border-right: 1px solid var(--y2w-border-soft); background: var(--y2w-surface-1); }
.feedback-filters { padding: 14px; border-bottom: 1px solid var(--y2w-glass-border); }
.filter-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; }
.feedback-list { flex: 1; min-height: 0; overflow-y: auto; padding: 8px; }
.feedback-list-item { width: 100%; position: relative; display: block; text-align: left; color: var(--y2w-text); border: 1px solid transparent; background: transparent; border-radius: var(--y2w-r-md); padding: 12px 13px; cursor: pointer; transition: all .18s ease; }
.feedback-list-item:hover { background: var(--y2w-bg-4); }
.feedback-list-item.active { background: var(--y2w-green-surface-soft); border-color: var(--y2w-green-border); }
.feedback-list-item strong { display: block; margin: 7px 30px 6px 0; color: var(--y2w-text-h); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 14px; }
.list-item-top, .list-meta { display: flex; align-items: center; gap: 8px; }
.list-item-top { justify-content: space-between; }
.feedback-number { color: var(--y2w-text-muted); font-family: var(--y2w-font-mono); font-size: 11px; }
.list-meta { color: var(--y2w-text-muted); font-size: 11px; }
.list-meta span:not(:last-child)::after { content: '·'; margin-left: 8px; }
.unread-badge { position: absolute; right: 13px; bottom: 14px; min-width: 19px; height: 19px; padding: 0 5px; border-radius: 10px; color: var(--y2w-on-green); background: var(--y2w-green); font-size: 10px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; }
.status-pill { display: inline-flex; align-items: center; white-space: nowrap; padding: 2px 8px; border-radius: 10px; font-size: 10px; border: 1px solid var(--y2w-border-strong); }
.status-waiting_admin { color: var(--y2w-status-waiting); background: var(--y2w-status-waiting-bg); border-color: var(--y2w-status-waiting-border); }
.status-waiting_user { color: var(--y2w-blue); background: var(--y2w-blue-bg); border-color: var(--y2w-blue-border); }
.status-resolved { color: var(--y2w-green-light); background: var(--y2w-green-surface-soft); border-color: var(--y2w-green-border); }
.feedback-pagination { justify-content: center; padding: 8px; border-top: 1px solid var(--y2w-glass-border); }
.conversation-panel { min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
.conversation-head { min-height: 58px; display: flex; align-items: center; gap: 10px; padding: 9px 14px; border-bottom: 1px solid var(--y2w-border-soft); }
.conversation-title { min-width: 0; flex: 1; }
.conversation-title-line { display: flex; align-items: center; gap: 9px; }
.conversation-title h2 { color: var(--y2w-text-h); font-size: 15px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.conversation-title p { color: var(--y2w-text-muted); font-size: 10px; margin-top: 2px; }
.status-select { width: 150px; }
.mobile-back { display: none; border: 0; background: none; color: var(--y2w-text); cursor: pointer; font-size: 20px; }
.task-context { margin: 12px 18px 0; padding: 11px 13px; border: 1px solid var(--y2w-border-soft); border-radius: var(--y2w-r-md); background: var(--y2w-bg-2); }
.task-context > div:first-child { display: flex; gap: 10px; align-items: center; }
.task-context span { color: var(--y2w-text-muted); font-size: 11px; }
.task-context strong { color: var(--y2w-text); font-size: 13px; }
.task-context-meta { display: flex; gap: 12px; margin-top: 5px; }
.task-context code { color: var(--y2w-green-light); font-size: 11px; }
.task-context p { color: var(--y2w-danger-muted-text); margin-top: 7px; font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.message-list { flex: 1; min-height: 0; overflow-y: auto; padding: 12px 16px; }
.message-row { display: flex; flex-direction: column; margin-bottom: 10px; align-items: flex-start; }
.message-row.message-user { align-items: flex-end; }
.message-identity { color: var(--y2w-text-muted); font-size: 9px; margin: 0 4px 2px; }
.message-bubble { max-width: min(72%, 720px); padding: 8px 11px 6px; border-radius: 12px; background: var(--y2w-bg-5); border: 1px solid var(--y2w-border-soft); }
.message-user .message-bubble { background: var(--y2w-green-surface-soft); border-color: var(--y2w-green-border-soft); }
.message-bubble p { color: var(--y2w-text); font-size: 13px; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.45; }
.message-bubble time { display: block; color: var(--y2w-text-muted); text-align: right; font-size: 8px; margin-top: 3px; }
.message-images { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 9px; }
.message-images img { width: 112px; height: 78px; object-fit: cover; border-radius: 7px; border: 1px solid var(--y2w-border-strong); }
.reply-box { flex: 0 0 auto; padding: 8px 12px 10px; border-top: 1px solid var(--y2w-border-soft); background: var(--y2w-surface-0); }
.reply-actions { display: flex; justify-content: space-between; align-items: center; margin-top: 5px; }
.reply-action-hints { display: flex; align-items: center; gap: 10px; min-width: 0; }
.resolved-tip { color: var(--y2w-status-waiting); font-size: 10px; margin-bottom: 4px; }
.file-picker { display: inline-flex; align-items: center; gap: 5px; color: var(--y2w-text-muted); cursor: pointer; font-size: 12px; }
.file-picker:hover { color: var(--y2w-green-light); }
.reply-shortcuts { color: var(--y2w-text-muted); font-size: 10px; white-space: nowrap; }
.file-picker input, .upload-zone input { display: none; }
.selected-files { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; }
.selected-files span { display: inline-flex; align-items: center; gap: 5px; max-width: 220px; padding: 3px 7px; color: var(--y2w-text-muted); background: var(--y2w-bg-4); border-radius: 6px; font-size: 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.selected-files button { border: 0; background: none; color: var(--y2w-danger-muted-text); cursor: pointer; }
.conversation-empty { flex: 1; display: flex; flex-direction: column; justify-content: center; align-items: center; color: var(--y2w-text-muted); }
.conversation-empty h2 { color: var(--y2w-text); margin-top: 12px; font-size: 17px; }
.conversation-empty p { margin-top: 3px; font-size: 12px; }
.form-grid { display: grid; grid-template-columns: 1fr 1.4fr; gap: 12px; }
.feedback-create-form { padding-top: 12px; }
.upload-zone { width: 100%; min-height: 88px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px; border: 1px dashed var(--y2w-border-strongest); border-radius: var(--y2w-r-md); color: var(--y2w-text-muted); cursor: pointer; }
.upload-zone:hover { border-color: var(--y2w-green-border-strong); color: var(--y2w-green-light); }
.create-selected-files { width: 100%; }
.contact-dialog-body { padding: 12px 0 6px; }
.wechat-qr-wrap { display: flex; justify-content: center; margin-bottom: 14px; }
.wechat-qr-image { display: block; width: min(100%, 260px); height: auto; border-radius: var(--y2w-r-sm); background: var(--y2w-bg-inverse); border: 1px solid var(--y2w-border-stronger); }
.contact-card {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 14px;
  padding: 16px;
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-md);
  background: var(--y2w-bg-3);
  box-shadow: inset 0 1px 0 var(--y2w-bg-4), 0 1px 4px var(--y2w-inset-lo);
}
.contact-card span { color: var(--y2w-text-muted); }
.contact-card strong { color: var(--y2w-text-h); font-family: var(--y2w-font-mono); font-size: 17px; }
.contact-tip { color: var(--y2w-text-muted); margin-top: 14px; font-size: 12px; line-height: 1.7; }

@media (max-width: 760px) {
  .feedback-page-head { align-items: flex-start; }
  .feedback-page-head p { display: none; }
  .head-actions .el-button { padding: 7px 9px; }
  .feedback-shell { height: calc(100svh - 125px); min-height: 0; display: block; }
  .feedback-sidebar, .conversation-panel { height: 100%; }
  .conversation-panel { display: none; }
  .mobile-detail .feedback-sidebar { display: none; }
  .mobile-detail .conversation-panel { display: flex; }
  .mobile-back { display: inline-flex; }
  .status-select { width: 126px; }
  .message-list { padding: 10px; }
  .message-bubble { max-width: 88%; }
  .form-grid { grid-template-columns: 1fr; gap: 0; }
  .feedback-dialog { width: 94vw !important; }
}

/* 手机横屏：宽度会超过 760px，但可用高度很小，仍按单栏详情布局处理。 */
@media (orientation: landscape) and (max-width: 900px) and (max-height: 600px) {
  :global(.app-main) { min-height: 0 !important; padding: 4px 6px 8px; }
  .feedback-view { min-height: 0; }
  .feedback-page-head { margin-bottom: 6px; }
  .feedback-page-head h1 { font-size: 17px; }
  .feedback-page-head p { display: none; }
  .head-actions { gap: 5px; }
  .head-actions .el-button { min-height: 28px !important; padding: 4px 7px !important; font-size: 12px !important; }
  .feedback-shell { height: calc(100svh - 90px); display: block; }
  .feedback-view:has(.mobile-detail) .feedback-page-head { display: none; }
  .feedback-view:has(.mobile-detail) .feedback-shell { height: calc(100svh - 12px); }
  .feedback-sidebar, .conversation-panel { height: 100%; }
  .conversation-panel { display: none; }
  .mobile-detail .feedback-sidebar { display: none; }
  .mobile-detail .conversation-panel { display: flex; }
  .mobile-back { display: inline-flex; }
  .status-select { width: 110px; }
  .message-list { padding: 8px 10px; overscroll-behavior: contain; }
  .message-bubble { max-width: 82%; }
  .reply-box { padding: 6px 10px 7px; }
  .reply-action-hints { gap: 7px; }
  .reply-shortcuts { font-size: 9px; }
}

@media (orientation: landscape) and (max-width: 900px) and (max-height: 600px) {
  .landscape-portrait-tip {
    position: fixed;
    z-index: 3000;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 24px;
    text-align: center;
    color: var(--y2w-text);
    background: var(--y2w-panel-read-1);
  }
  .landscape-portrait-tip-icon {
    color: var(--y2w-green-light);
    font-size: 42px;
    line-height: 1;
  }
  .landscape-portrait-tip h2 {
    color: var(--y2w-text-h);
    font-size: 19px;
  }
  .landscape-portrait-tip p {
    max-width: 360px;
    color: var(--y2w-text-muted);
    font-size: 13px;
    line-height: 1.7;
  }
}
</style>

<style>
@media (max-width: 760px) { .feedback-dialog { width: 94vw !important; } }
</style>
