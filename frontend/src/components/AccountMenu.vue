<template>
  <el-popover
    placement="bottom-end" :visible="open" :width="276" :offset="14"
    :show-arrow="false" :persistent="false" popper-class="account-popover"
  >
    <template #reference>
      <button
        ref="trigger" type="button" class="user-trigger"
        :aria-label="[name, quotaLabel, '打开账号菜单'].filter(Boolean).join('，')"
        :aria-expanded="open" :aria-controls="open ? 'account-panel' : undefined"
        @pointerenter="hover" @pointerleave="leave"
        @click="toggle" @keydown.down.prevent="openKeyboard"
      >
        <span class="quota-avatar" :class="tone">
          <svg v-if="quota" class="quota-ring" viewBox="0 0 44 44" aria-hidden="true">
            <circle class="ring-track" cx="22" cy="22" r="20" />
            <circle v-if="percent > 0" class="ring-progress" cx="22" cy="22" r="20"
              pathLength="100" stroke-dasharray="100" :stroke-dashoffset="100 - percent"
              transform="rotate(-90 22 22)" />
          </svg>
          <span class="account-seal">{{ Array.from(name)[0] }}</span>
        </span>
        <span class="user-name">{{ name }}</span>
        <el-icon><ArrowDown /></el-icon>
      </button>
    </template>

    <div
      id="account-panel" ref="panel" class="account-panel" role="group" aria-label="账号与额度"
      @pointerenter="cancelTimer" @pointerleave="leave"
      @keydown.down.prevent="step(1)" @keydown.up.prevent="step(-1)"
    >
      <div class="account-heading">
        <strong>{{ user.username || name }}</strong>
        <span>{{ userTypeLabel }}</span>
      </div>
      <section class="quota-summary" :class="tone" aria-label="转写额度">
        <div v-if="quota" class="balance">
          <span>剩余额度</span>
          <strong>{{ quota.unlimited ? '∞ 无限制' : percentLabel }}</strong>
        </div>
        <template v-if="quota && !quota.unlimited">
          <div class="quota-track" role="progressbar" aria-label="剩余额度" :aria-valuenow="percent" :aria-valuetext="percentLabel">
            <span :style="{ width: percent + '%' }"></span>
          </div>
          <div class="quota-line"><span>可用 / 总额度</span><b>{{ duration(remaining) }} / {{ duration(quota.total_seconds) }}</b></div>
          <div class="quota-line"><span>已消耗</span><b>{{ duration(quota.used_seconds) }}</b></div>
          <div v-if="quota.reserved_seconds" class="quota-line"><span>任务预占</span><b>{{ duration(quota.reserved_seconds) }}</b></div>
        </template>
        <button type="button" class="quota-rules-link" aria-haspopup="dialog" @click="command('rules')">
          查看额度规则<el-icon><ArrowRight /></el-icon>
        </button>
      </section>
      <button v-if="user.user_type === 'guest' || showPhoneBadge" type="button" class="account-action" @click="command('profile')">
        <el-icon><Iphone /></el-icon>{{ showPhoneBadge ? '认证手机号' : '游客转正' }}
      </button>
      <button type="button" class="account-action" @click="command('profile')">
        <el-icon><User /></el-icon>个人主页
      </button>
      <button type="button" class="account-action" @click="command('logout')">
        <el-icon><SwitchButton /></el-icon>退出登录
      </button>
      <div class="dropdown-links">
        <a href="https://github.com/yuc3656/y2w" target="_blank" rel="noopener noreferrer"
          title="在 GitHub 查看 Y2W 源码">GitHub <el-icon><TopRight /></el-icon></a>
        <button type="button" @click="copyShare" title="点击复制分享文案"><el-icon><Share /></el-icon>点我分享</button>
      </div>
    </div>
  </el-popover>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, ArrowRight, Iphone, Share, SwitchButton, TopRight, User } from '@element-plus/icons-vue'

const props = defineProps({ user: { type: Object, required: true }, quota: Object })
const emit = defineEmits(['refresh', 'command'])
const route = useRoute()
const trigger = ref(null)
const panel = ref(null)
const open = ref(false)
let pinned = false
let timer

const userTypeLabel = computed(() => {
  const map = { guest: '游客', user: '正式', admin: '管理员', top: 'TOP' }
  return map[props.user.user_type] || ''
})

const showPhoneBadge = computed(() => {
  const u = props.user
  return u.user_type !== 'guest' && u.user_type !== 'top' && !u.phone_verified
})

function copyShare() {
  const text = '分享一个超好用的音视频转文本工具！上传文件或粘贴B站链接就能自动转写成文字，支持SRT字幕、Markdown等多格式导出。点击试用：https://www.ai-y2w.com/landing.html'

  if (navigator.clipboard) {
    navigator.clipboard.writeText(text).then(() => {
      ElMessage.success('分享文案已复制，去粘贴给好友吧')
    }).catch(() => {
      ElMessage.warning('复制失败，请手动复制')
    })
  } else {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.left = '-9999px'
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    ElMessage.success('分享文案已复制，去粘贴给好友吧')
  }
}

const name = computed(() => props.user.display_name || props.user.username || userTypeLabel.value)
const remaining = computed(() => {
  const q = props.quota
  if (!q || q.unlimited) return 0
  return Math.max(0, q.remaining_seconds ?? ((q.total_seconds || 0) - (q.used_seconds || 0) - (q.reserved_seconds || 0)))
})
const percent = computed(() => {
  if (props.quota?.unlimited) return 100
  const total = props.quota?.total_seconds
  return total > 0 ? Math.min(100, remaining.value * 100 / total) : 0
})
const percentLabel = computed(() => percent.value > 0 && percent.value < 1 ? '<1%' : Math.floor(percent.value) + '%')
const tone = computed(() => !props.quota ? '' : percent.value < 10 ? 'critical' : percent.value < 50 ? 'low' : '')
const quotaLabel = computed(() => {
  if (!props.quota) return ''
  return props.quota.unlimited ? '额度无限制' : '剩余额度 ' + percentLabel.value
})

function duration(seconds = 0) {
  if (seconds < 60) return seconds + ' 秒'
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor(seconds % 3600 / 60)
  return [hours && hours + ' 小时', minutes && minutes + ' 分钟'].filter(Boolean).join(' ')
}

// 悬停预览，点击后固定。浮层挂在 body，指针经过头像与浮层间隙时暂缓关闭。
function cancelTimer() { clearTimeout(timer) }
function show() {
  cancelTimer()
  if (open.value) return
  open.value = true
  emit('refresh')
}
function close() {
  cancelTimer()
  pinned = false
  open.value = false
}
function hover(event) {
  if (event.pointerType !== 'mouse') return
  cancelTimer()
  timer = setTimeout(show, 200)
}
function leave(event) {
  if (event.pointerType !== 'mouse' || pinned) return
  cancelTimer()
  timer = setTimeout(close, 250)
}
function toggle(event) {
  if (pinned) return close()
  if (!event.detail) return openKeyboard()
  pinned = true
  show()
}
async function openKeyboard() {
  pinned = true
  show()
  await nextTick()
  panel.value?.querySelector('button')?.focus()
}
function step(delta) {
  const items = [...panel.value.querySelectorAll('button, a')]
  const index = items.indexOf(document.activeElement)
  items[(index + items.length + delta) % items.length]?.focus()
}
function closeOutside(event) {
  if (!trigger.value?.contains(event.target) && !panel.value?.contains(event.target)) close()
}
function restoreFocus() {
  close()
  trigger.value?.focus({ preventScroll: true })
}
function escape(event) {
  if (event.key === 'Escape' && open.value) restoreFocus()
}
function command(name) {
  restoreFocus()
  emit('command', name)
}
watch(() => route.path, close)
onMounted(() => {
  document.addEventListener('pointerdown', closeOutside)
  document.addEventListener('focusin', closeOutside)
  document.addEventListener('keydown', escape)
})
onUnmounted(() => {
  cancelTimer()
  document.removeEventListener('pointerdown', closeOutside)
  document.removeEventListener('focusin', closeOutside)
  document.removeEventListener('keydown', escape)
})
</script>

<style scoped>
.user-trigger {
  display:flex; align-items:center; gap:8px; border:0; background:none; cursor:pointer;
  min-height:44px; color:var(--y2w-text); border-radius:24px;
}
.user-trigger > .el-icon { font-size:13px; color:var(--y2w-text-muted); transition:transform .22s }
.user-trigger[aria-expanded=true] > .el-icon { transform:rotate(180deg) }
.user-name {
  font-size:14px; font-weight:550; max-width:120px;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
}
.quota-avatar, .quota-summary { --meter:var(--y2w-green) }
.low { --meter:var(--y2w-warning-2) }
.critical { --meter:var(--y2w-danger-2) }
.quota-avatar {
  position:relative; display:grid; place-items:center; width:44px; height:44px;
  flex:none; border-radius:50%; transition:box-shadow .25s;
}
.user-trigger:is(:hover,[aria-expanded=true]) .quota-avatar { box-shadow:0 0 0 4px var(--y2w-green-glow) }
.account-seal {
  display:grid; place-items:center; width:32px; height:32px; border-radius:50%;
  background:var(--y2w-green); color:var(--y2w-on-green); font:650 15px/1 var(--y2w-font);
}
.quota-ring { position:absolute; inset:0; width:100%; height:100%; fill:none; stroke-width:2.6 }
.ring-track { stroke:color-mix(in srgb,var(--meter) 20%,transparent) }
.ring-progress { stroke:var(--meter); stroke-linecap:round }
@media (max-width:1130px) {
  .user-name { display:none }
  .user-trigger { gap:3px }
}
@media (max-width:800px) {
  .user-trigger > .el-icon { display:none }
  .account-seal { width:28px; height:28px; font-size:14px }
  .quota-ring { width:40px; height:40px; inset:2px }
}
:global(.el-popper.el-popover.account-popover) {
  max-width:calc(100vw - 22px); padding:0; overflow:hidden;
  border-radius:18px!important; border:1px solid var(--line)!important;
  background:var(--y2w-bg-card)!important; box-shadow:var(--river-shadow)!important;
}
.account-panel {
  padding:14px 10px 6px; color:var(--y2w-text); background:var(--paper-surface);
  font:400 13px/1.5 var(--y2w-font); letter-spacing:.01em;
  max-height:calc(100dvh - 96px); overflow:auto; overscroll-behavior:contain;
}
.account-heading, .balance, .quota-line {
  display:flex; align-items:center; justify-content:space-between; gap:8px;
}
.account-heading { padding:0 9px 12px }
.account-heading strong { font-size:15px; color:var(--y2w-text-h); overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
.account-heading span { flex:none; font-size:12px; color:var(--y2w-text-muted) }
.quota-summary {
  margin:0 2px 6px; padding:10px 13px 0; border-radius:12px;
  background:color-mix(in srgb,var(--y2w-green) 6%,transparent);
}
.balance { font-weight:550; color:var(--y2w-text-h) }
.balance strong { font-size:19px; letter-spacing:-.03em; font-variant-numeric:tabular-nums }
.quota-track { height:5px; background:var(--line); border-radius:6px; margin:7px 0 12px }
.quota-track span { display:block; height:100%; border-radius:inherit; background:var(--meter) }
.quota-line { font-size:12px; color:var(--y2w-text-muted); margin-block:5px }
.quota-line b { color:var(--y2w-text); font-weight:500; font-variant-numeric:tabular-nums; text-align:right }
.account-panel button, .dropdown-links a {
  display:flex; align-items:center; gap:9px; cursor:pointer; border:0; background:none;
  font:inherit; color:inherit; text-decoration:none;
}
.account-panel .quota-rules-link { width:100%; min-height:36px; font-size:12px; color:var(--y2w-green); justify-content:space-between }
.account-panel .quota-rules-link:hover { text-decoration:underline; text-underline-offset:3px }
.account-action { padding:0 12px; width:100%; min-height:38px; border-radius:9px }
.account-action .el-icon { font-size:16px }
.account-action:is(:hover,:focus-visible) { background:var(--y2w-green-glow); color:var(--y2w-text-h) }
.dropdown-links {
  margin-top:5px; border-top:1px solid var(--line); padding-top:4px;
  display:grid; grid-template-columns:1fr 1fr; font-size:12px; color:var(--y2w-text-muted);
}
.dropdown-links :is(a,button) { min-height:36px; justify-content:center; gap:5px }
.dropdown-links :is(a,button):hover { color:var(--y2w-green) }
@media (prefers-reduced-motion:no-preference) {
  .ring-progress { transition:stroke-dashoffset .45s ease,stroke .25s }
  .quota-track span { transition:width .45s ease }
}
</style>
