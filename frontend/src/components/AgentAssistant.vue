<template>
  <div class="agent-host">
    <!-- 悬浮球：一只会喷水的小鲸鱼 -->
    <button
      v-show="!open"
      type="button"
      class="agent-ball"
      :class="{ 'is-busy': streaming }"
      title="站内助手"
      aria-label="打开站内助手"
      @click="toggle(true)"
    >
      <!--
        纯内联 SVG + CSS 动画，不引图片也不跑 JS 循环：
        · whale-bob   整个身体轻轻上下浮动
        · whale-tail  尾鳍绕根部摆动
        · whale-blink 偶尔眨眼
        · whale-spout 周期性从气孔喷水（静止时保持有水柱，别留一坨水悬在头上）
        所有动画只动 transform / opacity，走合成层，不触发重排。
      -->
      <svg class="agent-whale" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
        <g class="whale-spout">
          <circle class="spout-drop spout-1" cx="21" cy="12.6" r="1.5" />
          <circle class="spout-drop spout-2" cx="17.4" cy="14.4" r="1.1" />
          <circle class="spout-drop spout-3" cx="24.8" cy="14.4" r="1.1" />
        </g>
        <g class="whale-tail">
          <path d="M33.2 29.8c2.4-3.4 4.9-4.9 7.1-3.8-1 1.4-2.4 2.4-4 3 1.9.5 3.3 1.7 4 3.4-2.3.9-5-.3-7.3-2.6z" />
        </g>
        <ellipse class="whale-body" cx="21" cy="29.2" rx="14" ry="9.6" />
        <path
          class="whale-belly"
          d="M8.4 31.2c2.7 4.5 7.2 6.8 12.9 6.8 5.2 0 9.4-1.9 12.1-5.3-2.9 1.4-6.7 2.2-10.9 2.2-5.6 0-10.4-1.3-14.1-3.7z"
        />
        <path
          class="whale-fin"
          d="M16.4 32.1c1.5 2.9 3.9 4.6 6.9 5-1.5-1.9-2.4-3.9-2.6-5.9-1.6.7-3 .9-4.3.9z"
        />
        <g class="whale-eye">
          <circle cx="14.2" cy="26.4" r="2.1" />
          <circle class="whale-eye-glint" cx="15" cy="25.6" r="0.72" />
        </g>
        <path class="whale-mouth" d="M10.8 30.2c1.6 1.6 3.6 2.1 5.7 1.7" />
        <path class="whale-blowhole" d="M20.4 19.4c1.2-1.1 2.7-1.1 3.9-.2" />
      </svg>
      <span class="agent-ball-bubble" />
    </button>

    <!-- 对话面板 -->
    <transition name="agent-panel">
      <section v-show="open" ref="panelRef" class="agent-panel" :class="`is-${panelSize}`">
        <header class="agent-head">
          <div class="agent-head-title">
            <el-icon><ChatLineRound /></el-icon>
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
            <p class="agent-empty-title">我可以帮你：</p>
            <ul class="agent-empty-list">
              <li v-for="item in suggestions" :key="item" @click="send(item)">{{ item }}</li>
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
  ChatLineRound, Close, Delete, Promotion, Select, WarnTriangleFilled,
} from '@element-plus/icons-vue'
import AgentCard from './agent/AgentCard.vue'
import AgentUploadCard from './agent/AgentUploadCard.vue'
import { streamChat, fetchAgentConfig, dropConversation } from '../utils/agentApi'

const route = useRoute()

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

async function toggle(next) {
  open.value = typeof next === 'boolean' ? next : !open.value
  if (open.value) {
    await refreshConfig()
    await nextTick()
    inputRef.value?.focus?.()
    scrollToBottom()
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

function onReadingModeChange() {
  const reading = document.body.classList.contains('note-reading-open')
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
  if (event.key === 'Escape' && open.value) toggle(false)
}

watch(open, (value) => {
  if (value) document.body.classList.add('agent-open')
  else document.body.classList.remove('agent-open')
})

onMounted(() => {
  refreshConfig()
  document.addEventListener('keydown', onKeydown)
  const observer = new MutationObserver(onReadingModeChange)
  observer.observe(document.body, { attributes: true, attributeFilter: ['class'] })
  onUnmountedObserver = () => observer.disconnect()
})
let onUnmountedObserver = null

onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown)
  if (onUnmountedObserver) onUnmountedObserver()
  document.body.classList.remove('agent-open')
  if (controller) controller.abort()
})

defineExpose({ openPanel: () => toggle(true) })
</script>

<style scoped>
.agent-host {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 90;
  font-family: var(--y2w-font);
}

/* ---- 悬浮球 ---- */
/* ---- 悬浮球：小鲸鱼 ---- */

/* 海洋配色固定写在这里，不跟主题走：鲸鱼就该是海的颜色，五套主题下都要认得出来。
   （themes:audit 只管 tokens.css 的令牌漏映射，组件内的局部色板不参与。）
   取值经过实测：身体 #2b7fa9 在五套主题的球底上都 ≥3.3:1 —— 原来看起来更"亮蓝"的
   #3e9fd1 在 read/eyecare/light 三套浅色主题上只有 2.7~2.9，鲸鱼会糊在背景里。 */
.agent-ball {
  --whale-body: #2b7fa9;
  --whale-body-deep: #1f6689;
  --whale-belly: #cfeaf8;
  --whale-line: #10344a;
  --whale-spout: #a8e0f4;
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid var(--y2w-green-border);
  background: var(--y2w-surface-1);
  cursor: pointer;
  overflow: hidden;
  box-shadow: 0 6px 20px var(--y2w-shadow-heavy-2);
  transition: transform var(--y2w-duration) var(--y2w-ease), background var(--y2w-duration) var(--y2w-ease),
    box-shadow var(--y2w-duration) var(--y2w-ease);
}
.agent-ball:hover {
  transform: translateY(-2px) scale(1.04);
  background: var(--y2w-green-surface-soft);
  box-shadow: 0 10px 26px var(--y2w-shadow-heavy-2);
}
.agent-ball:active {
  transform: translateY(0) scale(0.97);
}
.agent-whale {
  width: 40px;
  height: 40px;
  display: block;
  overflow: visible;
  animation: whale-bob 4.6s ease-in-out infinite;
}

/* 身体、肚皮、胸鳍、眼睛、嘴 */
.whale-body {
  fill: var(--whale-body);
}
.whale-belly {
  fill: var(--whale-belly);
  opacity: 0.9;
}
.whale-fin {
  fill: var(--whale-body-deep);
  opacity: 0.75;
}
.whale-tail {
  fill: var(--whale-body-deep);
  transform-box: fill-box;
  transform-origin: 0% 50%;
  animation: whale-tail 2.6s ease-in-out infinite;
}
.whale-eye circle:first-child {
  fill: var(--whale-line);
}
.whale-eye-glint {
  fill: #ffffff;
}
.whale-eye {
  transform-box: fill-box;
  transform-origin: 50% 50%;
  animation: whale-blink 5.4s ease-in-out infinite;
}
.whale-mouth,
.whale-blowhole {
  fill: none;
  stroke: var(--whale-line);
  stroke-width: 1.1;
  stroke-linecap: round;
  opacity: 0.7;
}
.whale-blowhole {
  stroke-width: 1;
  opacity: 0.45;
}

/* 气孔水柱：默认常驻（静止时也好看），忙碌时喷得更勤 */
.whale-spout {
  opacity: 1;
  animation: whale-spout 6.2s ease-in-out infinite;
}
.spout-drop {
  fill: var(--whale-spout);
  animation: whale-drop 6.2s ease-out infinite;
}
.spout-2 { animation-delay: 0.12s; }
.spout-3 { animation-delay: 0.24s; }

/* 忙碌（正在回答）：气泡亮起来，喷水加快 */
.agent-ball-bubble {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 0 0 1.5px var(--whale-body);
  opacity: 0;
  transform: scale(0.6);
  transition: opacity 0.2s ease, transform 0.2s ease;
}
.agent-ball.is-busy .agent-ball-bubble {
  opacity: 1;
  animation: whale-bubble 1.4s ease-in-out infinite;
}
.agent-ball.is-busy .whale-spout,
.agent-ball.is-busy .spout-drop {
  animation-duration: 2.2s;
}

@keyframes whale-bob {
  0%, 100% { transform: translateY(0.6px); }
  50% { transform: translateY(-1.8px); }
}
@keyframes whale-tail {
  0%, 100% { transform: rotate(-7deg); }
  50% { transform: rotate(7deg); }
}
/* 眨眼：绝大部分时间睁着，只在 94%~97% 压扁一下 */
@keyframes whale-blink {
  0%, 92%, 100% { transform: scaleY(1); }
  95% { transform: scaleY(0.12); }
}
@keyframes whale-spout {
  0% { opacity: 0; }
  6% { opacity: 0; }
  13% { opacity: 1; }
  26% { opacity: 1; }
  38% { opacity: 0; }
  100% { opacity: 0; }
}
@keyframes whale-drop {
  0% { transform: translateY(1.5px); opacity: 0; }
  12% { transform: translateY(0); opacity: 1; }
  26% { transform: translateY(-4px); opacity: 1; }
  38% { transform: translateY(-7px); opacity: 0; }
  100% { transform: translateY(-7px); opacity: 0; }
}
@keyframes whale-bubble {
  0%, 100% { transform: translateY(0) scale(0.75); opacity: 0.65; }
  50% { transform: translateY(-2px) scale(1.05); opacity: 1; }
}

/* 尊重系统的"减少动态效果"：全部动画停掉，但鲸鱼本身照常显示 */
@media (prefers-reduced-motion: reduce) {
  .agent-whale,
  .whale-tail,
  .whale-eye,
  .whale-spout,
  .spout-drop,
  .agent-ball.is-busy .agent-ball-bubble {
    animation: none !important;
  }
  .whale-spout { opacity: 1; }
  .agent-ball.is-busy .agent-ball-bubble { opacity: 1; transform: none; }
  .agent-ball,
  .agent-ball-bubble { transition: none; }
}

/* ---- 面板 ---- */
.agent-panel {
  position: fixed;
  right: 20px;
  bottom: 78px;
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
  border-radius: var(--y2w-r-md);
  box-shadow: 0 18px 48px var(--y2w-shadow-heavy-2);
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
  padding: 9px 12px;
  border-bottom: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
}
.agent-head-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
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

.agent-empty { color: var(--y2w-text-muted); font-size: 12px; }
.agent-empty-title { margin: 0 0 6px; }
.agent-empty-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.agent-empty-list li {
  padding: 7px 10px;
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-panel-bg-soft);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.agent-empty-list li:hover {
  border-color: var(--y2w-green-border);
  color: var(--y2w-green);
}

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
  .agent-host { right: auto; bottom: 12px; left: 12px; }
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
