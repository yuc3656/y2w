<template>
  <div class="agent-card" :class="`agent-card--${card.type}`" :data-card-type="card.type">
    <!-- 搜索结果 -->
    <template v-if="card.type === 'search_results'">
      <div class="agent-card-head">
        <el-icon><Search /></el-icon>
        <span>找到 {{ (card.items || []).length }} 个相关结果</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="(item, idx) in card.items" :key="`${item.result_key || item.task_id || idx}`" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openItem(item)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span v-if="item.is_mine" class="tag tag-mine">我的</span>
              <span v-else-if="item.is_public" class="tag tag-public">公开</span>
              <span v-else class="tag tag-shared">共享</span>
              <span v-if="item.library_title" class="tag tag-lib">{{ item.library_title }}</span>
            </span>
          </button>
          <p v-if="snippetOf(item)" class="agent-card-snippet">{{ snippetOf(item) }}</p>
        </li>
      </ul>
    </template>

    <!-- 任务列表：可勾选 + 可「勾选后接着聊」 -->
    <template v-else-if="card.type === 'task_list'">
      <div class="agent-card-head">
        <el-icon><Tickets /></el-icon>
        <span>{{ card.title || `最近 ${(card.items || []).length} 个任务` }}</span>
        <span v-if="selectable" class="agent-card-hint">点一行选中</span>
      </div>
      <ul class="agent-card-list">
        <li
          v-for="item in card.items || []"
          :key="item.task_id"
          class="agent-card-item agent-card-item--pick"
          :class="{ 'is-selected': isSelected(item.task_id) }"
          :data-task-id="item.task_id"
          :data-selected="isSelected(item.task_id) ? '1' : '0'"
        >
          <button
            v-if="selectable"
            type="button"
            class="agent-card-pick"
            :aria-pressed="isSelected(item.task_id) ? 'true' : 'false'"
            @click="toggle(item.task_id)"
          >
            <span class="pick-box" :class="{ 'is-on': isSelected(item.task_id) }"></span>
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span class="tag" :class="statusClass(item.status)">{{ item.status_label || item.status }}</span>
            </span>
          </button>
          <button v-else type="button" class="agent-card-link" @click="openTask(item.task_id)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span class="tag" :class="statusClass(item.status)">{{ item.status_label || item.status }}</span>
            </span>
          </button>
          <button
            v-if="selectable"
            type="button"
            class="agent-card-open"
            title="打开任务详情"
            aria-label="打开任务详情"
            @click="openTask(item.task_id)"
          >
            <el-icon><TopRight /></el-icon>
          </button>
        </li>
      </ul>
      <div v-if="actions.length" class="agent-card-actions">
        <button
          v-for="action in actions"
          :key="action.label"
          type="button"
          class="agent-action-btn"
          :class="{ 'is-primary': action.primary }"
          :disabled="actionBlocked(action)"
          :data-action="action.label"
          @click="runAction(action)"
        >
          {{ action.label }}
        </button>
        <span v-if="card.asked" class="agent-card-tip">已发出，等助手回复…</span>
        <span v-else-if="needsSelection && !selectedCount" class="agent-card-tip">
          先选一个任务，再用右边的按钮继续
        </span>
      </div>
    </template>

    <!-- 单个任务 -->
    <template v-else-if="card.type === 'task'">
      <div class="agent-card-head">
        <el-icon><Tickets /></el-icon>
        <span>任务</span>
      </div>
      <button type="button" class="agent-card-link" @click="openTask(card.task_id)">
        <span class="agent-card-title">{{ card.title || card.task_id }}</span>
        <span class="agent-card-tags">
          <span class="tag tag-mine">{{ card.status || '已提交' }}</span>
        </span>
      </button>
    </template>

    <!-- 额度 -->
    <template v-else-if="card.type === 'quota'">
      <div class="agent-card-head">
        <el-icon><Odometer /></el-icon>
        <span>本月转写额度</span>
      </div>
      <div class="agent-card-body">
        <p class="quota-main">{{ card.text || '—' }}</p>
        <div v-if="!card.unlimited" class="quota-bar">
          <span class="quota-bar-fill" :style="{ width: `${quotaPercent}%` }"></span>
        </div>
        <p v-if="!card.unlimited" class="agent-card-tip">已用 {{ usedMinutes }} 分钟 / 共 {{ totalHours }} 小时，每月 1 日刷新</p>
      </div>
    </template>

    <!-- 导出下载 -->
    <template v-else-if="card.type === 'downloads'">
      <div class="agent-card-head">
        <el-icon><Download /></el-icon>
        <span>导出《{{ card.title || card.task_id }}》</span>
      </div>
      <div class="agent-card-actions agent-card-actions--wrap">
        <a
          v-for="item in card.items || []"
          :key="item.format"
          class="agent-action-btn"
          :href="item.url"
          :data-format="item.format"
        >{{ item.label }}</a>
      </div>
    </template>

    <!-- 反馈草稿：**提交动作只在用户点按钮时发生** -->
    <template v-else-if="card.type === 'feedback_draft'">
      <div class="agent-card-head">
        <el-icon><ChatDotSquare /></el-icon>
        <span>{{ submittedNo ? '反馈已提交' : '反馈草稿（尚未提交）' }}</span>
      </div>
      <div class="agent-card-body">
        <div class="feedback-meta">
          <span class="tag tag-shared">{{ categoryLabel }}</span>
          <span v-if="card.related_task_id" class="tag tag-lib">关联任务</span>
        </div>
        <p class="feedback-title">{{ card.title }}</p>
        <p class="feedback-content">{{ card.content }}</p>

        <template v-if="submittedNo">
          <p class="feedback-done">
            <el-icon><CircleCheck /></el-icon>
            已提交，编号 <strong>{{ submittedNo }}</strong>
          </p>
          <div class="agent-card-actions">
            <button type="button" class="agent-action-btn" @click="goFeedback">去反馈中心查看</button>
          </div>
        </template>
        <template v-else>
          <div class="agent-card-actions">
            <button
              type="button"
              class="agent-action-btn is-primary"
              :disabled="submitting"
              data-action="confirm-feedback"
              @click="submitFeedback"
            >{{ submitting ? '提交中…' : (card.confirm_label || '确认提交反馈') }}</button>
            <button
              type="button"
              class="agent-action-btn"
              :disabled="submitting"
              data-action="revise-feedback"
              @click="revise"
            >{{ card.cancel_label || '我再改改' }}</button>
          </div>
          <p v-if="submitError" class="agent-card-error">{{ submitError }}</p>
          <p v-else class="agent-card-tip">点确认后才会真正提交给管理员；{{ card.expires_in_minutes || 30 }} 分钟内有效。</p>
        </template>
      </div>
    </template>
    <!-- 设置已更新：卡片到达即在前端生效，不等用户刷新 -->
    <template v-else-if="card.type === 'settings'">
      <div class="agent-card-head">
        <el-icon><Setting /></el-icon>
        <span>{{ card.title || '已更新设置' }}</span>
      </div>
      <div class="agent-card-body">
        <ul class="settings-changes">
          <li v-for="(item, idx) in card.changes || []" :key="`${item.key}-${idx}`">
            <span class="settings-label">{{ item.label }}</span>
            <el-icon class="settings-arrow"><Right /></el-icon>
            <strong class="settings-value">{{ item.to }}</strong>
          </li>
        </ul>
        <p class="agent-card-tip">已保存到账号，换设备也是这个设置。</p>
      </div>
    </template>

    <!-- 文档库列表 -->
    <template v-else-if="card.type === 'library_list'">
      <div class="agent-card-head">
        <el-icon><Collection /></el-icon>
        <span>{{ card.title || '文档库' }}</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="item in card.items || []" :key="item.library_id" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openLibrary(item.library_id)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span class="tag" :class="item.is_public ? 'tag-public' : 'tag-shared'">
                {{ item.is_public ? '公开' : '私有' }}
              </span>
              <span class="tag tag-lib">{{ item.doc_count || 0 }} 篇</span>
            </span>
          </button>
          <p v-if="item.description" class="agent-card-snippet">{{ item.description }}</p>
        </li>
      </ul>
    </template>

    <!-- 文档库详情 -->
    <template v-else-if="card.type === 'library_detail'">
      <div class="agent-card-head">
        <el-icon><Collection /></el-icon>
        <span>《{{ card.title }}》共 {{ card.doc_count || 0 }} 篇</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="item in card.items || []" :key="item.task_id || item.item_id" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openLibraryItem(card.library_id, item)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
          </button>
        </li>
      </ul>
    </template>

    <!-- 反馈列表 -->
    <template v-else-if="card.type === 'feedback_list'">
      <div class="agent-card-head">
        <el-icon><ChatDotRound /></el-icon>
        <span>我的反馈{{ card.unread_total ? `（${card.unread_total} 条未读）` : '' }}</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="item in card.items || []" :key="item.feedback_no" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="goFeedback">
            <span class="agent-card-title">{{ item.title }}</span>
            <span class="agent-card-tags">
              <span v-if="item.unread_count" class="tag tag-failed">{{ item.unread_count }} 未读</span>
              <span class="tag" :class="item.status === 'RESOLVED' ? 'tag-done' : 'tag-running'">
                {{ item.status_label || item.status }}
              </span>
            </span>
          </button>
          <p class="agent-card-snippet">{{ item.category_label }} · {{ item.feedback_no }}</p>
        </li>
      </ul>
    </template>

    <!-- 反馈详情 -->
    <template v-else-if="card.type === 'feedback_detail'">
      <div class="agent-card-head">
        <el-icon><ChatDotRound /></el-icon>
        <span>《{{ card.title }}》{{ card.status_label }}</span>
      </div>
      <div class="agent-card-body">
        <div class="feedback-thread">
          <div
            v-for="(msg, idx) in card.messages || []"
            :key="msg.id || idx"
            class="feedback-msg"
            :class="{ 'is-admin': msg.sender_type === 'ADMIN' }"
          >
            <span class="feedback-who">{{ msg.sender_type === 'ADMIN' ? '管理员' : '我' }}</span>
            <p class="feedback-text">{{ msg.content }}</p>
          </div>
          <p v-if="!(card.messages || []).length" class="agent-card-tip">这条反馈还没有新消息。</p>
        </div>
        <div class="agent-card-actions">
          <button type="button" class="agent-action-btn" @click="goFeedback">去反馈中心</button>
        </div>
      </div>
    </template>

    <!-- 笔记 -->
    <template v-else-if="card.type === 'note'">
      <div class="agent-card-head">
        <el-icon><Document /></el-icon>
        <span>笔记已保存</span>
      </div>
      <div class="agent-card-body">
        <p class="feedback-title">{{ card.title }}</p>
        <p class="feedback-content">{{ card.excerpt }}</p>
        <div class="agent-card-actions">
          <button type="button" class="agent-action-btn" @click="openTask(card.task_id)">打开任务笔记</button>
        </div>
      </div>
    </template>

    <!-- 笔记列表 -->
    <template v-else-if="card.type === 'note_list'">
      <div class="agent-card-head">
        <el-icon><Document /></el-icon>
        <span>《{{ card.title }}》的笔记（{{ (card.items || []).length }}）</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="item in card.items || []" :key="item.note_id" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openTask(card.task_id)">
            <span class="agent-card-title">{{ item.excerpt || '(空笔记)' }}</span>
          </button>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ChatDotRound,
  ChatDotSquare,
  CircleCheck,
  Collection,
  Document,
  Download,
  Odometer,
  Right,
  Search,
  Setting,
  Tickets,
  TopRight,
} from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'

import { confirmFeedback } from '../../utils/agentApi'
import { fetchCurrentUser } from '../../utils/auth'
import { applyRemoteNoteReading } from '../../utils/noteReading'
import { applyRemoteTheme } from '../../utils/theme'

// 卡片对象级别的"已应用过"标记：组件重挂载时不再重复套用（同一张卡片只生效一次）
const appliedCards = new WeakSet()

const props = defineProps({
  card: { type: Object, required: true },
})
// ask：把一句话发回对话（"勾选后接着说"）；navigate：跳转后收起面板
const emit = defineEmits(['navigate', 'ask'])
const router = useRouter()

const selected = ref(new Set())
const submitting = ref(false)
const submittedNo = ref('')
const submitError = ref('')

const CATEGORY_LABELS = {
  task_failure: '任务转写失败',
  bug: '功能异常',
  suggestion: '功能建议',
  question: '使用疑问',
  other: '其他',
}
const categoryLabel = computed(() => CATEGORY_LABELS[props.card.category] || props.card.category || '反馈')

const selectable = computed(() => props.card.select === 'single' || props.card.select === 'multiple')
const multiple = computed(() => props.card.select === 'multiple')
const actions = computed(() => props.card.actions || [])
const needsSelection = computed(() => actions.value.some(action => action.requires === 'selection'))
const selectedCount = computed(() => selected.value.size)

const quotaPercent = computed(() => {
  const total = Number(props.card.total_seconds || 0)
  const used = Number(props.card.used_seconds || 0)
  if (!total) return 0
  return Math.min(100, Math.round((used / total) * 100))
})
const usedMinutes = computed(() => Math.floor(Number(props.card.used_seconds || 0) / 60))
const totalHours = computed(() => Math.round(Number(props.card.total_seconds || 0) / 3600))

function snippetOf(item) {
  const segs = item.snippet_segments || []
  const text = segs.length
    ? segs.map(seg => seg.text).join('')
    : (item.snippet || '')
  return (text || '').replace(/\s+/g, ' ').trim().slice(0, 120)
}

function statusClass(status) {
  if (status === 'completed') return 'tag-done'
  if (status === 'failed') return 'tag-failed'
  return 'tag-running'
}

function isSelected(taskId) {
  return selected.value.has(taskId)
}

function toggle(taskId) {
  const next = new Set(selected.value)
  if (next.has(taskId)) {
    next.delete(taskId)
  } else {
    if (!multiple.value) next.clear()
    next.add(taskId)
  }
  selected.value = next
}

function actionBlocked(action) {
  if (props.card.asked) return true
  return action.requires === 'selection' && !selectedCount.value
}

function resolveActionText(action) {
  const ids = [...selected.value]
  const first = (props.card.items || []).find(item => item.task_id === ids[0])
  return (action.template || action.label || '')
    .replace(/\{task_id\}/g, ids.join('、'))
    .replace(/\{title\}/g, first?.title || '')
}

function runAction(action) {
  if (actionBlocked(action)) return
  const text = resolveActionText(action).trim()
  if (!text) return
  if (action.kind === 'navigate') {
    openTask([...selected.value][0])
    return
  }
  emit('ask', text)
}

function openTask(taskId) {
  if (!taskId) return
  emit('navigate')
  router.push(`/task/${taskId}`)
}

function openItem(item) {
  if (item.result_type === 'document' && item.library_id && item.item_id) {
    emit('navigate')
    router.push({
      path: `/library/${item.library_id}`,
      query: { item: String(item.item_id) },
    })
    return
  }
  openTask(item.task_id)
}

async function submitFeedback() {
  if (submitting.value || submittedNo.value) return
  submitting.value = true
  submitError.value = ''
  try {
    const result = await confirmFeedback(props.card.token)
    submittedNo.value = result?.feedback_no || '已提交'
  } catch (err) {
    submitError.value = err?.message || '提交失败，请稍后再试'
  } finally {
    submitting.value = false
  }
}

function revise() {
  emit('ask', '这条反馈我想改一下')
}

function goFeedback() {
  emit('navigate')
  router.push('/feedback')
}

function openLibrary(libId) {
  if (!libId) return
  emit('navigate')
  router.push(`/library/${libId}`)
}

function openLibraryItem(libId, item) {
  if (libId && item?.item_id) {
    emit('navigate')
    router.push({ path: `/library/${libId}`, query: { item: String(item.item_id) } })
    return
  }
  openTask(item?.task_id)
}

/**
 * 设置卡片到达时把改动应用到当前页面。
 *
 * 不这么做就会出现"助手说改好了、屏幕毫无变化"——这是最糟的一类失败。
 * theme 走 applyRemoteTheme（服务端已经写库，这里只同步本地状态与缓存）；
 * 昵称变了才重新拉一次用户信息，让页眉跟着变。
 */
onMounted(() => {
  const card = props.card
  if (card?.type !== 'settings' || appliedCards.has(card)) return
  appliedCards.add(card)
  const patch = card.client_apply || {}
  if (patch.theme) applyRemoteTheme(patch.theme)
  if (patch.noteReading) applyRemoteNoteReading(patch.noteReading)
  const renamed = (card.changes || []).some(item => item.key === 'display_name')
  if (renamed) fetchCurrentUser().catch(() => {})
})
</script>

<style scoped>
.agent-card {
  margin-top: 8px;
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-panel-bg-soft);
  overflow: hidden;
}
.agent-card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  font-size: 12px;
  color: var(--y2w-text-muted);
  border-bottom: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
}
.agent-card-hint {
  margin-left: auto;
  font-size: 11px;
  opacity: 0.75;
}
.agent-card-body {
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.agent-card-list {
  list-style: none;
  margin: 0;
  padding: 4px;
  max-height: 260px;
  overflow-y: auto;
}
.agent-card-item + .agent-card-item {
  border-top: 1px dashed var(--y2w-border-soft);
}
.agent-card-item--pick {
  display: flex;
  align-items: center;
  gap: 2px;
  border-radius: 4px;
}
.agent-card-item--pick.is-selected {
  background: var(--y2w-bg-3);
}
.agent-card-link,
.agent-card-pick {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex: 1;
  min-width: 0;
  padding: 6px;
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: 4px;
  cursor: pointer;
  color: var(--y2w-text);
  font-family: var(--y2w-font);
}
.agent-card-pick {
  align-items: center;
}
.agent-card-link:hover,
.agent-card-pick:hover {
  background: var(--y2w-bg-3);
  color: var(--y2w-green);
}
.pick-box {
  flex: none;
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 1.5px solid var(--y2w-border-strong);
  position: relative;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.pick-box.is-on {
  border-color: var(--y2w-green);
  background:
    radial-gradient(circle at center, var(--y2w-green) 0 3.5px, transparent 4px);
}
.agent-card-title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.agent-card-tags {
  display: inline-flex;
  gap: 4px;
  flex: none;
}
.agent-card-open {
  flex: none;
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--y2w-text-muted);
  cursor: pointer;
}
.agent-card-open:hover {
  color: var(--y2w-green);
  background: var(--y2w-bg-3);
}
.tag {
  font-size: 10px;
  line-height: 15px;
  padding: 0 5px;
  border-radius: 7px;
  border: 1px solid var(--y2w-border-soft);
  color: var(--y2w-text-muted);
  white-space: nowrap;
  max-width: 90px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tag-mine { color: var(--y2w-green); border-color: var(--y2w-green-border); }
.tag-public { color: var(--y2w-text); border-color: var(--y2w-border-strong); }
.tag-shared { color: var(--y2w-text-muted); }
.tag-lib { color: var(--y2w-text-muted); border-style: dashed; max-width: 110px; }
.tag-done { color: var(--y2w-green); border-color: var(--y2w-green-border); }
.tag-failed { color: var(--y2w-danger-2); border-color: currentColor; }
.tag-running { color: var(--y2w-warning-2); border-color: currentColor; }
.agent-card-snippet {
  margin: 0 6px 6px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--y2w-text-muted);
}
.agent-card-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  border-top: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
  flex-wrap: wrap;
}
.agent-card-actions--wrap {
  border-top: 0;
}
.agent-action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 10px;
  font-size: 12px;
  font-family: var(--y2w-font);
  border-radius: 12px;
  border: 1px solid var(--y2w-border-strong);
  background: transparent;
  color: var(--y2w-text);
  cursor: pointer;
  text-decoration: none;
  transition: color 0.15s ease, border-color 0.15s ease, background 0.15s ease;
}
.agent-action-btn:hover:not(:disabled) {
  color: var(--y2w-green);
  border-color: var(--y2w-green-border);
  background: var(--y2w-bg-3);
}
.agent-action-btn.is-primary {
  color: var(--y2w-green);
  border-color: var(--y2w-green-border);
}
.agent-action-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.agent-card-tip {
  font-size: 11px;
  color: var(--y2w-text-muted);
  margin: 0;
}
.agent-card-error {
  margin: 0;
  font-size: 11px;
  color: var(--y2w-danger-2);
}
.quota-main {
  margin: 0;
  font-size: 14px;
  color: var(--y2w-text);
}
.quota-bar {
  height: 4px;
  border-radius: 2px;
  background: var(--y2w-bg-3);
  overflow: hidden;
}
.quota-bar-fill {
  display: block;
  height: 100%;
  background: var(--y2w-green);
}
.feedback-meta {
  display: flex;
  gap: 4px;
}
.feedback-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--y2w-text);
}
.feedback-content {
  margin: 0;
  max-height: 150px;
  overflow-y: auto;
  font-size: 12px;
  line-height: 1.6;
  color: var(--y2w-text-muted);
  white-space: pre-wrap;
}
.feedback-done {
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 0;
  font-size: 12px;
  color: var(--y2w-green);
}
.settings-changes {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.settings-changes li {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--y2w-text);
}
.settings-label {
  color: var(--y2w-text-muted);
}
.settings-arrow {
  font-size: 11px;
  color: var(--y2w-text-muted);
}
.settings-value {
  color: var(--y2w-green);
  font-weight: 600;
}
.feedback-thread {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 220px;
  overflow-y: auto;
}
.feedback-msg {
  padding: 6px 8px;
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-bg-1);
  border: 1px solid var(--y2w-border-soft);
}
.feedback-msg.is-admin {
  border-color: var(--y2w-green-border);
}
.feedback-who {
  font-size: 11px;
  color: var(--y2w-text-muted);
}
.feedback-text {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--y2w-text);
  white-space: pre-wrap;
}
</style>
