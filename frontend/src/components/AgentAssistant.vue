<template>
  <div class="agent-host" :class="{ 'in-reader': inReader, 'panel-open': open }" :style="inReader ? {} : hostStyle">
    <!-- 阅读页通过共用的快捷栏打开同一个对话。 -->
    <button
      v-show="!open && !inReader"
      ref="ballEl"
      type="button"
      class="agent-ball"
      :class="{ 'is-busy': streaming, 'is-dragging': dragging }"
      title="站内助手（可以拖动）"
      aria-label="打开站内助手"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @click="toggle(true)"
    >
      <AssistantMark />
      <span class="agent-ball-bubble" />
    </button>

    <!-- 对话面板 -->
    <transition name="agent-panel">
      <section
        v-show="open"
        ref="panelRef"
        class="agent-panel"
        :class="`is-${panelSize}`"
        :style="panelStyle"
      >
        <header class="agent-head">
          <div class="agent-head-title">
            <span class="agent-emblem"><AssistantMark /></span>
            <span>站内助手</span>
            <span v-if="quotaLabel" class="agent-head-quota">{{ quotaLabel }}</span>
          </div>
          <div class="agent-head-actions">
            <button
              v-if="messages.length"
              type="button"
              class="agent-head-btn"
              title="清空对话"
              @click="resetConversation"
            >
              <el-icon><Delete /></el-icon>
            </button>
            <button type="button" class="agent-head-btn" title="收起" @click="toggle(false)">
              <el-icon><Close /></el-icon>
            </button>
          </div>
        </header>

        <div ref="scrollRef" class="agent-body">
          <!-- 空状态 -->
          <div v-if="!messages.length" class="agent-empty">
            <div class="agent-landscape">
              <p class="agent-empty-title">想了解什么？</p>
            </div>
            <ul class="agent-empty-list">
              <li v-for="item in suggestions" :key="item">
                <button type="button" @click="send(item)">{{ item }} <span aria-hidden="true">↗</span></button>
              </li>
            </ul>
          </div>

          <!-- 消息 -->
          <div
            v-for="msg in messages"
            :key="msg.id"
            class="agent-msg"
            :class="`agent-msg--${msg.role}`"
          >
            <div class="agent-bubble">
              <div v-if="msg.role === 'assistant'" class="agent-md" v-html="render(msg.text)" />
              <p v-else class="agent-plain">{{ msg.text }}</p>

              <div v-if="msg.tools.length" class="agent-tools">
                <span v-for="(tool, idx) in msg.tools" :key="idx" class="agent-tool-chip">
                  <el-icon v-if="tool.ok"><Select /></el-icon>
                  <el-icon v-else><WarnTriangleFilled /></el-icon>
                  {{ toolLabel(tool) }}
                </span>
              </div>

              <template v-for="(card, idx) in msg.cards" :key="`c-${idx}`">
                <AgentUploadCard
                  v-if="card.type === 'upload'"
                  :card="card"
                  @uploaded="onUploaded"
                />
                <AgentCard
                  v-else
                  :card="card"
                  @navigate="toggle(false)"
                  @ask="text => askFromCard(card, text)"
                />
              </template>

              <p v-if="msg.error" class="agent-error">{{ msg.error }}</p>
            </div>
          </div>

          <p v-if="streaming && !currentText" class="agent-thinking">正在思考…</p>
        </div>

        <footer class="agent-foot">
          <el-input
            ref="inputRef"
            v-model="draft"
            type="textarea"
            :rows="2"
            resize="none"
            :placeholder="placeholder"
            :maxlength="maxInputChars"
            show-word-limit
            class="agent-input"
            @keydown.enter.exact.prevent="send()"
          />
          <button
            type="button"
            class="agent-send"
            :disabled="!draft.trim() || streaming"
            @click="send()"
          >
            <el-icon><Promotion /></el-icon>
          </button>
        </footer>
      </section>
    </transition>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Close, Delete, Promotion, Select, WarnTriangleFilled,
} from '@element-plus/icons-vue'
import AssistantMark from './AssistantMark.vue'
import AgentCard from './agent/AgentCard.vue'
import AgentUploadCard from './agent/AgentUploadCard.vue'
import { readUserConfig, saveSetting } from '../utils/userConfig'
import { streamChat, fetchAgentConfig, dropConversation } from '../utils/agentApi'

const route = useRoute()
const inReader = computed(() => route.name === 'TaskDetail')

const suggestions = [
  '帮我找几篇讲 AI 部署的文档',
  '我最近的任务转完了吗',
  '任务失败了怎么排查',
  '把界面换成浅色主题',
]

const open = ref(false)
const panelSize = ref('normal')
const draft = ref('')
const messages = ref([])
const streaming = ref(false)
const currentText = ref('')
const conversationId = ref(null)
const enabled = ref(true)
const maxInputChars = ref(1000)
const quota = ref(null)

const scrollRef = ref(null)
const inputRef = ref(null)
let controller = null
let seq = 0

/* ---------------------------------------------------------------- 悬浮球拖动
 *
 * 位置存**归一化比例**而不是像素：换屏幕尺寸（笔记本 ↔ 大屏、手机横竖屏）后
 * 像素坐标会跑到屏幕外，比例不会。storage 里是 { rx, ry }，各 0~1，表示
 * 在「可摆放空间」里的相对位置；可摆放空间 = 视口减去球自身尺寸。
 *
 * 远端同步走 /user/config（与主题、阅读偏好同一套通用 KV），所以换设备也跟着走。
 * localStorage 只用来让首帧就对位，避免先出现在默认位置再跳过去。
 */
const POS_STORAGE_KEY = 'y2w-agent-ball'
const POS_CONFIG_KEY = 'agent_ball_pos'
const DRAG_THRESHOLD = 4          // 小于这个位移算点击，不算拖动
const BALL_SIZE = 48              // 与 CSS 一致（移动端 44，按实际 rect 校正）

const ballEl = ref(null)
const ballPos = ref(null)         // { x, y } 视口坐标（左上角）；null = 用 CSS 默认位置
const dragging = ref(false)
const wideViewport = ref(true)    // >=901px 才让面板跟着球走；窄屏是底部抽屉
let suppressClickUntil = 0
let dragState = null

const hostStyle = computed(() =>
  ballPos.value
    ? { left: `${ballPos.value.x}px`, top: `${ballPos.value.y}px`, right: 'auto', bottom: 'auto' }
    : {},
)

/**
 * 面板跟随悬浮球：贴球的上方，水平方向优先右对齐，越界就夹回来。
 * 只有球被拖过（ballPos 有值）且不是窄屏时才接管 —— 其余情况全交给 CSS 默认值。
 */
const panelStyle = computed(() => {
  if (inReader.value || !ballPos.value || !wideViewport.value || typeof window === 'undefined') return {}
  const vw = window.innerWidth
  const vh = window.innerHeight
  const size = ballEl.value?.offsetWidth || BALL_SIZE
  const panelW = Math.min(380, vw - 32)
  // 与 CSS 的 height: 560 / max-height: calc(100vh - 120px) 保持一致
  const panelH = Math.min(560, vh - 120)
  const gap = 14
  // 水平：面板右边对齐球的右边，夹在视口内
  let left = ballPos.value.x + size - panelW
  left = Math.max(8, Math.min(left, vw - panelW - 8))
  // 垂直：优先放球上方，上方不够就翻到下方
  const above = ballPos.value.y - gap - panelH
  if (above >= 8) {
    return { left: `${left}px`, top: `${above}px`, right: 'auto', bottom: 'auto' }
  }
  const below = ballPos.value.y + size + gap
  return {
    left: `${left}px`,
    top: `${Math.min(below, vh - panelH - 8)}px`,
    right: 'auto',
    bottom: 'auto',
  }
})

/** CSS 里声明的默认位置换算成视口坐标（桌面右下、窄屏左下），用于"拖回原位即复位" */
function defaultBallPosition() {
  const size = ballEl.value?.offsetWidth || BALL_SIZE
  const vw = window.innerWidth
  const vh = window.innerHeight
  if (vw <= 900) return { x: 12, y: vh - size - 64 }
  return { x: vw - size - 20, y: vh - size - 88 }
}

function clampBall(x, y) {
  const size = ballEl.value?.offsetWidth || BALL_SIZE
  const maxX = Math.max(0, window.innerWidth - size)
  const maxY = Math.max(0, window.innerHeight - size)
  return { x: Math.min(Math.max(0, x), maxX), y: Math.min(Math.max(0, y), maxY) }
}

function applyRatio(rx, ry) {
  const size = ballEl.value?.offsetWidth || BALL_SIZE
  const spanX = Math.max(0, window.innerWidth - size)
  const spanY = Math.max(0, window.innerHeight - size)
  ballPos.value = clampBall(rx * spanX, ry * spanY)
}

function storeLocal() {
  if (!ballPos.value) {
    try { localStorage.removeItem(POS_STORAGE_KEY) } catch { /* 隐私模式 */ }
    return
  }
  const size = ballEl.value?.offsetWidth || BALL_SIZE
  const spanX = Math.max(1, window.innerWidth - size)
  const spanY = Math.max(1, window.innerHeight - size)
  const payload = {
    rx: +(ballPos.value.x / spanX).toFixed(4),
    ry: +(ballPos.value.y / spanY).toFixed(4),
  }
  try { localStorage.setItem(POS_STORAGE_KEY, JSON.stringify(payload)) } catch { /* 忽略 */ }
  // 顺手同步到账号，换设备也能跟着走；失败不打扰用户（同 theme.js 的取舍）
  saveSetting(POS_CONFIG_KEY, JSON.stringify(payload)).catch(() => {})
}

function onPointerDown(event) {
  if (event.button !== undefined && event.button !== 0) return
  const rect = event.currentTarget.getBoundingClientRect()
  dragState = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    originX: rect.left,
    originY: rect.top,
    moved: false,
  }
  // 指针捕获：手指/鼠标滑出球体范围后依然能收到 move/up
  event.currentTarget.setPointerCapture?.(event.pointerId)
}

function onPointerMove(event) {
  if (!dragState || dragState.pointerId !== event.pointerId) return
  const dx = event.clientX - dragState.startX
  const dy = event.clientY - dragState.startY
  if (!dragState.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD) return
  dragState.moved = true
  dragging.value = true
  ballPos.value = clampBall(dragState.originX + dx, dragState.originY + dy)
}

function onPointerUp(event) {
  if (!dragState || dragState.pointerId !== event.pointerId) return
  const moved = dragState.moved
  event.currentTarget.releasePointerCapture?.(event.pointerId)
  dragState = null
  dragging.value = false
  if (!moved) return                 // 没动过 → 交给 click 打开面板

  // 拖回默认位置附近就复位，省得用户找不到"恢复"入口
  const target = defaultBallPosition()
  if (ballPos.value && Math.hypot(ballPos.value.x - target.x, ballPos.value.y - target.y) < 24) {
    ballPos.value = null
  }
  storeLocal()
  // 拖动结束浏览器会补一个 click，必须吃掉，否则松手就弹出面板。
  // 窗口取 250ms：够覆盖那次补偿 click，又不至于让"拖完立刻点"被吞。
  suppressClickUntil = Date.now() + 250
}

function onResize() {
  wideViewport.value = window.innerWidth > 900
  if (ballPos.value) {
    ballPos.value = clampBall(ballPos.value.x, ballPos.value.y)
  }
}

const placeholder = computed(() =>
  streaming.value ? '正在回答…' : '问我找文档、查任务、传文件…（Enter 发送）',
)

const quotaLabel = computed(() => {
  const usage = quota.value?.usage
  if (!usage) return ''
  if (!usage.daily_messages) return ''
  return `今日 ${usage.messages_today}/${usage.daily_messages}`
})

/* ---------------- 渲染 ---------------- */

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/**
 * 助手回答的极简 Markdown 子集渲染。
 *
 * 为什么不复用 utils/markdown.js：那个模块会拉入 md-editor-v3 + mermaid
 * （约 850KB），助手常驻在 App.vue 里，不能把这份重量塞进主包。
 * 这里只支持段落 / 无序列表 / 有序列表 / **加粗** / `行内代码`，
 * 而且**先整体转义再套格式**，所以不存在 HTML 注入面。
 */
function render(text) {
  if (!text) return ''
  const lines = String(text).replace(/\r\n/g, '\n').split('\n')
  const html = []
  let listType = ''

  const inline = (raw) => escapeHtml(raw)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')

  const closeList = () => {
    if (listType) {
      html.push(`</${listType}>`)
      listType = ''
    }
  }

  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed) {
      closeList()
      continue
    }
    const bullet = /^[-*+]\s+(.*)$/.exec(trimmed)
    const ordered = /^\d+[.)]\s+(.*)$/.exec(trimmed)
    if (bullet) {
      if (listType !== 'ul') { closeList(); html.push('<ul>'); listType = 'ul' }
      html.push(`<li>${inline(bullet[1])}</li>`)
    } else if (ordered) {
      if (listType !== 'ol') { closeList(); html.push('<ol>'); listType = 'ol' }
      html.push(`<li>${inline(ordered[1])}</li>`)
    } else {
      closeList()
      html.push(`<p>${inline(trimmed)}</p>`)
    }
  }
  closeList()
  return html.join('')
}

function toolLabel(tool) {
  const map = {
    search_documents: '检索文档',
    submit_url_task: '提交转写',
    list_my_tasks: '查看任务',
    diagnose_task: '诊断任务',
    request_file_upload: '上传文件',
  }
  return map[tool.name] || tool.name
}

/* ---------------- 交互 ---------------- */

let trigger = null
async function toggle(next) {
  // 刚拖完球会补一个 click，这里吃掉它：否则每次挪位置都会顺手弹出面板
  if (Date.now() < suppressClickUntil) return
  if (!open.value) trigger = document.activeElement
  open.value = typeof next === 'boolean' ? next : !open.value
  if (open.value) {
    await refreshConfig()
    await nextTick()
    if (!open.value) return
    inputRef.value?.focus?.()
    scrollToBottom()
  } else {
    await nextTick()
    trigger?.focus?.({ preventScroll: true })
    trigger = null
  }
}

function scrollToBottom() {
  nextTick(() => {
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function newMessage(role, text = '') {
  seq += 1
  const msg = { id: `m-${seq}`, role, text, tools: [], cards: [], error: '' }
  messages.value.push(msg)
  return msg
}

async function refreshConfig() {
  try {
    const cfg = await fetchAgentConfig()
    enabled.value = !!cfg.enabled
    maxInputChars.value = cfg.limits?.max_input_chars || 1000
    quota.value = cfg
  } catch (err) {
    console.warn('[agent] 读取配置失败:', err)
  }
}

/**
 * 卡片里的「勾选后接着说」：把拼好的话直接发进对话。
 *
 * 用 message.cards 里的同一份对象打标记（asked），避免同一张卡片被连点两次发出两条消息；
 * 面板收起交给卡片自己的 navigate 事件。
 */
function askFromCard(card, text) {
  const content = (text || '').trim()
  if (!content || streaming.value) return
  card.asked = true
  send(content)
}

async function send(text) {
  const content = (typeof text === 'string' ? text : draft.value).trim()
  if (!content || streaming.value) return
  if (!enabled.value) {
    ElMessage.warning('助手功能尚未开启')
    return
  }

  draft.value = ''
  newMessage('user', content)
  const reply = newMessage('assistant')
  streaming.value = true
  currentText.value = ''
  scrollToBottom()

  controller = new AbortController()
  let raf = 0

  const flush = () => {
    raf = 0
    reply.text = currentText.value
    scrollToBottom()
  }
  const scheduleFlush = () => {
    if (!raf) raf = requestAnimationFrame(flush)
  }

  try {
    await streamChat(
      {
        message: content,
        conversation_id: conversationId.value,
        context: { page: route.path, task_id: route.params?.taskId || null },
      },
      {
        signal: controller.signal,
        onEvent(event) {
          const data = event.data || {}
          switch (event.event) {
            case 'meta':
              conversationId.value = data.conversation_id || conversationId.value
              break
            case 'text':
              currentText.value += data.delta || ''
              scheduleFlush()
              break
            case 'tool_call':
              reply.tools.push({ name: data.name, ok: null, args: data.args })
              break
            case 'tool_result': {
              const target = [...reply.tools].reverse().find(tool => tool.name === data.name && tool.ok === null)
              if (target) target.ok = !!data.ok
              else reply.tools.push({ name: data.name, ok: !!data.ok })
              break
            }
            case 'card':
              reply.cards.push(event.data)
              break
            case 'usage':
              quota.value = { ...(quota.value || {}), lastTokens: data }
              break
            case 'error':
              // input_truncated 只是告知，不算失败
              if (data.code === 'input_truncated') {
                ElMessage.warning(data.message)
              } else {
                reply.error = data.message || '出错了'
              }
              break
            case 'done':
              reply.text = currentText.value
              break
            default:
              break
          }
        },
      },
    )
  } catch (err) {
    if (err?.name === 'AbortError') {
      reply.text = currentText.value || '（已停止）'
    } else {
      reply.error = err.message || '助手请求失败'
    }
  } finally {
    if (raf) cancelAnimationFrame(raf)
    reply.text = currentText.value
    streaming.value = false
    controller = null
    scrollToBottom()
    refreshConfig()
  }
}

async function resetConversation() {
  if (controller) controller.abort()
  await dropConversation(conversationId.value)
  conversationId.value = null
  messages.value = []
  currentText.value = ''
}

function onUploaded(taskId) {
  const reply = messages.value[messages.value.length - 1]
  if (reply && reply.role === 'assistant') {
    reply.text = (reply.text || '') + `\n\n已完成上传（任务 ${taskId.slice(0, 12)}…），转写完成后会出现在任务列表里。`
  }
}

/* ---------------- 与全屏阅读模式协调 ---------------- */

let wasReading = false
function onReadingModeChange() {
  const reading = document.body.classList.contains('note-reading-open')
  // 打开助手也会改变 body 的 class，仅处理真正的阅读模式切换。
  if (reading === wasReading) return
  wasReading = reading
  if (reading && open.value) {
    panelSize.value = 'normal'
    open.value = false
    collapsedByReading = true
  } else if (!reading && collapsedByReading) {
    open.value = true
    collapsedByReading = false
  }
}
let collapsedByReading = false

function onKeydown(event) {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    toggle(false)
  }
}

watch(open, (value) => {
  if (value) document.body.classList.add('agent-open')
  else document.body.classList.remove('agent-open')
})

onMounted(() => {
  refreshConfig()
  document.addEventListener('keydown', onKeydown)

  // 悬浮球位置：先用本地缓存把位置定住（不然会先出现在默认位置再跳一下），
  // 本地没有时再问一次账号配置（换新设备/清了缓存的情况）。
  wideViewport.value = window.innerWidth > 900
  window.addEventListener('resize', onResize)
  let cached = null
  try {
    cached = JSON.parse(localStorage.getItem(POS_STORAGE_KEY) || 'null')
  } catch {
    cached = null
  }
  if (cached && Number.isFinite(cached.rx) && Number.isFinite(cached.ry)) {
    applyRatio(cached.rx, cached.ry)
  } else {
    readUserConfig()
      .then(config => {
        if (!ballEl.value || ballPos.value || dragState) return
        const raw = config?.[POS_CONFIG_KEY]
        const remote = raw ? JSON.parse(raw) : null
        if (remote && Number.isFinite(remote.rx) && Number.isFinite(remote.ry)) {
          applyRatio(remote.rx, remote.ry)
          try { localStorage.setItem(POS_STORAGE_KEY, JSON.stringify(remote)) } catch { /* 忽略 */ }
        }
      })
      .catch(() => {})
  }

  onReadingModeChange()
  const observer = new MutationObserver(onReadingModeChange)
  observer.observe(document.body, { attributes: true, attributeFilter: ['class'] })
  onUnmountedObserver = () => observer.disconnect()
})
let onUnmountedObserver = null

onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', onResize)
  if (onUnmountedObserver) onUnmountedObserver()
  document.body.classList.remove('agent-open')
  if (controller) controller.abort()
})

defineExpose({ open, streaming, openPanel: () => toggle(true) })
</script>

<style scoped>
.agent-host {
  position: fixed;
  right: 20px;
  /* 默认位置比过去（20px）高一些，离底部远点，不压着页面底缘 */
  bottom: 88px;
  z-index: 90;
  font-family: var(--y2w-font);
}

.agent-host.panel-open { z-index:950 }
.agent-host.in-reader.panel-open { z-index:1010 }
.agent-ball, .agent-emblem {
  display:inline-flex; align-items:center; justify-content:center; flex-shrink:0;
  background:var(--seal); color:var(--y2w-paper);
  border-radius:50%; border:1px solid color-mix(in srgb,var(--foil) 55%,transparent);
}
.agent-emblem { width:33px; height:33px }
.agent-ball {
  width:48px; height:48px; padding:0; position:relative; touch-action:none;
  user-select:none; cursor:grab; -webkit-tap-highlight-color:transparent;
  box-shadow:inset 0 0 0 3px var(--y2w-ink),inset 0 0 0 4px color-mix(in srgb,var(--foil) 42%,transparent),0 6px 19px var(--y2w-shadow-mid);
  transition:transform .3s,box-shadow .3s;
}
.agent-ball:hover:not(.is-dragging) { transform:translateY(-3px); box-shadow:inset 0 0 0 3px var(--y2w-ink),inset 0 0 0 4px color-mix(in srgb,var(--foil) 65%,transparent),0 10px 28px var(--y2w-shadow-strong) }
.agent-ball.is-dragging { cursor:grabbing; transition:none }
.agent-ball-bubble { position:absolute; right:0; top:1px; border-radius:50%; background:var(--y2w-twilight); border:2px solid var(--paper-surface); width:11px; height:11px; opacity:0 }
.agent-ball.is-busy .agent-ball-bubble { opacity:1 }

/* ---- 面板 ---- */
.agent-panel {
  position: fixed;
  right: 20px;
  bottom: clamp(16px, 6vh, 60px);
  display: flex;
  flex-direction: column;
  width: 380px;
  max-width: calc(100vw - 32px);
  height: 560px;
  max-height: calc(100vh - 120px);
  /* surface-1 的 alpha 只有 0.38（它本是叠在页面上的磨砂层），
     独立面板必须用实色底，否则背后内容会透出来 */
  background: var(--y2w-panel-bg-solid);
  border: 1px solid var(--y2w-border-strong);
  border-radius: 22px;
  box-shadow: 0 24px 84px -18px var(--y2w-shadow-heavy-2);
  overflow: hidden;
  /* 低于全屏阅读浮层(1000)，高于页眉与阅读快捷栏基线 */
  z-index: 950;
}

.agent-panel-enter-active,
.agent-panel-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}
.agent-panel-enter-from,
.agent-panel-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.98);
}

.agent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 14px 17px;
  border-bottom: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
}
.agent-head-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 15px;
  font-weight: 600;
  color: var(--y2w-text);
}
.agent-head-quota {
  font-size: 10px;
  font-weight: 400;
  color: var(--y2w-text-muted);
}
.agent-head-actions {
  display: flex;
  gap: 4px;
}
.agent-head-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--y2w-text-muted);
  cursor: pointer;
}
.agent-head-btn:hover {
  background: var(--y2w-bg-4);
  color: var(--y2w-text);
}

.agent-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.agent-empty { padding:3px }
.agent-landscape {
  background:linear-gradient(90deg,color-mix(in srgb,var(--y2w-ink) 68%,transparent),transparent 78%),url('/river-moon.webp') 65% 48%/cover;
  color:var(--y2w-paper); min-height:113px; border-radius:14px; display:flex; align-items:center; padding-left:17px
}
.agent-empty-title { color:inherit; margin:0; font:650 20px/1.6 var(--y2w-serif); letter-spacing:.05em }
.agent-empty-list { list-style:none; margin:13px 0 0; padding:0 }
.agent-empty-list button {
  display:flex; width:100%; justify-content:space-between; align-items:center; padding:13px 8px;
  color:var(--y2w-text); font:inherit; font-size:14px; background:none; border:0;
  border-bottom:1px solid var(--line); cursor:pointer; text-align:left; transition:padding .2s,color .2s;
}
.agent-empty-list button span { color:var(--brass) }
.agent-empty-list button:hover { padding-left:13px; color:var(--y2w-green) }

.agent-msg { display: flex; }
.agent-msg--user { justify-content: flex-end; }
.agent-bubble {
  max-width: 92%;
  font-size: 13px;
  line-height: 1.65;
  border-radius: var(--y2w-r-sm);
  padding: 8px 10px;
  border: 1px solid var(--y2w-border-soft);
  background: var(--y2w-panel-bg-soft);
  color: var(--y2w-text);
  overflow-wrap: anywhere;
}
.agent-msg--user .agent-bubble {
  background: var(--y2w-green-surface);
  border-color: var(--y2w-green-border);
  color: var(--y2w-text-h);
}
.agent-plain { margin: 0; white-space: pre-wrap; }
.agent-md :deep(p) { margin: 0 0 6px; }
.agent-md :deep(p:last-child) { margin-bottom: 0; }
.agent-md :deep(ul),
.agent-md :deep(ol) { margin: 4px 0; padding-left: 18px; }
.agent-md :deep(strong) { color: var(--y2w-text-h); }

.agent-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
}
.agent-tool-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 8px;
  border: 1px solid var(--y2w-border-soft);
  color: var(--y2w-text-muted);
}

.agent-error {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--y2w-danger-2);
}
.agent-thinking {
  margin: 0;
  font-size: 12px;
  color: var(--y2w-text-muted);
}

.agent-foot {
  display: flex;
  gap: 8px;
  align-items: flex-end;
  padding: 10px 12px;
  border-top: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
}
.agent-input { flex: 1; }
.agent-input :deep(.el-textarea__inner) {
  background: var(--y2w-panel-bg-soft);
  color: var(--y2w-text);
  box-shadow: none;
  border: 1px solid var(--y2w-glass-border);
  font-size: 13px;
  padding: 6px 8px;
}
.agent-input :deep(.el-textarea__inner:focus) {
  border-color: var(--y2w-green-border);
}
.agent-send {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: 1px solid var(--y2w-green-border);
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-green);
  color: var(--y2w-on-green);
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.agent-send:disabled { opacity: 0.4; cursor: default; }

/* ---- 移动端 / 窄窗口 / 横屏手机 ----
   断点必须和阅读快捷栏对齐：`.reader-quick-rail` 的「右下角胶囊」形态在
   ReaderSidebar.vue 里是 `@media (max-width: 900px)`，加上项目约定的横屏手机条件。
   只写 640 的话，641~900 这一段（横屏手机 844×390 正是其一）会把助手球留在右下角，
   和图标的胶囊叠在一起。 */
@media (max-width: 900px),
       (orientation: landscape) and (max-height: 500px) and (max-width: 1024px) {
  .agent-host { right: auto; bottom: 64px; left: 12px; }
  .agent-panel {
    right: 0;
    bottom: 0;
    left: auto;
    width: 100vw;
    max-width: 100vw;
    height: 76vh;
    max-height: 76vh;
    border-radius: var(--y2w-r-md) var(--y2w-r-md) 0 0;
  }
  .agent-ball { width: 44px; height: 44px; }
}

/* 横屏手机很矮（≈390px 高），76vh 只剩 296px，聊天区太挤 → 用满高度 */
@media (orientation: landscape) and (max-height: 500px) {
  .agent-panel { height: 92vh; max-height: 92vh; }
}
</style>
