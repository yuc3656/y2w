<template>
  <div id="app-layout">
    <!-- Header（登录页不显示） -->
    <header v-if="showHeader" class="app-header">
      <div class="header-content">
        <div class="header-left">
          <div class="logo anim-fade-up" @click="$router.push('/')">
            <!-- 漩涡图标 -->
            <svg class="logo-vortex" viewBox="0 0 32 32" width="26" height="26">
              <defs>
                <path id="petal" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" />
              </defs>
              <g transform="rotate(-20,16,16)">
                <use href="#petal" style="fill: var(--y2w-green)" opacity="0.9" transform="rotate(30,16,16)" />
                <use href="#petal" style="fill: var(--y2w-control-off)" opacity="0.55" transform="rotate(300,16,16)" />
                <use href="#petal" style="fill: var(--y2w-green)" opacity="0.5" transform="rotate(210,16,16)" />
                <use href="#petal" style="fill: var(--y2w-border-light)" opacity="0.35" transform="rotate(120,16,16)" />
              </g>
              <circle cx="16" cy="16" r="2.5" style="fill: var(--y2w-green)" opacity="0.9" />
            </svg>
            <span class="title">
              <span class="title-char title-y" data-char="y">y</span>
              <span class="title-char title-2" data-char="2">2</span>
              <span class="title-char title-w" data-char="w">w</span>
            </span>
          </div>

          <!-- 导航菜单 -->
          <nav class="header-nav">
            <router-link to="/" class="nav-link" active-class="nav-link--active">
              <el-icon class="nav-icon"><Compass /></el-icon>
              <span class="nav-text">转文本</span>
            </router-link>
            <router-link to="/library" class="nav-link" active-class="nav-link--active">
              <el-icon class="nav-icon"><Collection /></el-icon>
              <span class="nav-text">文集</span>
            </router-link>
          </nav>
        </div>

        <!-- 搜索区域：按钮 + 搜索框，整体右对齐 -->
        <div class="header-search-area">
          <button
            v-if="authState.user && authState.user.user_type === 'guest'"
            class="upgrade-btn"
            @click="$router.push('/profile')"
          >游客转正</button>
          <button
            v-if="showPhoneBadge"
            class="phone-badge-btn"
            @click="$router.push('/profile')"
          >认证手机号</button>
          <div class="header-search" :class="{ 'hide-on-mobile': hideSearchOnMobile }">
            <el-input v-model="globalSearch" placeholder="搜索文档内容..." size="small" clearable class="header-search-input" autocomplete="off" @keyup.enter="doGlobalSearch">
              <template #prefix><el-icon :size="14"><Search /></el-icon></template>
            </el-input>
          </div>
        </div>

        <!-- 右侧分两段，桌面端连着排成一排，手机上待遇不同：

             .header-actions —— 主题 / 阅读历史 / 反馈。手机（竖屏与横屏）整组收进
             「更多」按钮拉出的下行（.header-actions.is-collapsed.is-open）。
             .header-right  —— 额度电池 / 用户下拉 / 登录。**任何时候都留在页眉上**：
             额度是随时要瞄一眼的状态，用户菜单是身份入口，两者都不该多点一次才看得见。 -->
        <div class="header-actions" ref="headerActionsEl" :class="{ 'is-collapsed': collapseActions, 'is-open': actionsOpen }">
          <!-- 主题切换：访客也需要，所以放在 authState.user 判断之外 -->
          <el-popover
            v-model:visible="themePopover"
            placement="bottom-end"
            :width="240"
            trigger="click"
            popper-class="theme-popover"
          >
            <div class="theme-panel">
              <div class="theme-panel-title">外观</div>
              <button
                v-for="t in THEMES"
                :key="t.id"
                type="button"
                class="theme-option"
                :class="{ 'is-active': themeState.current === t.id }"
                @click="chooseTheme(t.id)"
              >
                <span class="theme-swatch" aria-hidden="true">
                  <i :style="{ background: t.swatch[0] }"></i>
                  <i :style="{ background: t.swatch[1] }"></i>
                  <i :style="{ background: t.swatch[2] }"></i>
                </span>
                <span class="theme-meta">
                  <span class="theme-name">{{ t.label }}</span>
                  <span class="theme-desc">{{ t.desc }}</span>
                </span>
                <el-icon v-if="themeState.current === t.id" class="theme-check"><Select /></el-icon>
              </button>
            </div>
            <template #reference>
              <button class="theme-header-btn" title="切换外观" aria-label="切换外观">
                <el-icon><Brush /></el-icon>
                <span class="theme-label">主题</span>
              </button>
            </template>
          </el-popover>

          <template v-if="authState.user">
            <ReadingHistoryPopover />
            <button class="feedback-header-btn" title="反馈中心" aria-label="反馈中心" @click="$router.push('/feedback')">
              <el-icon><ChatDotRound /></el-icon>
              <span class="feedback-label">反馈</span>
              <span v-if="feedbackUnread" class="feedback-header-badge">{{ feedbackUnread > 99 ? '99+' : feedbackUnread }}</span>
            </button>
          </template>
        </div>

        <!-- 手机聚合按钮：位置**在 .header-right 左边**，所以手机上读起来是
             … 游客转正 | 更多 | 额度电池 | 个人中心 —— 个人中心永远是最右一个。
             桌面端它 display:none，不占位也不进 tab 序列，放在这儿对桌面没有影响。

             它自己不带任何功能，只是 .header-actions 那一组的开关 —— 按钮本体还是
             原来那些，不另做一套，所以不存在两处要同步维护的问题。

             未登录时不出现（见 collapseActions）：那时这一组里只有一个主题按钮，
             用一个按钮去收另一个按钮纯属多余。 -->
        <button
          v-if="collapseActions"
          ref="actionsToggleEl"
          class="header-actions-toggle"
          :class="{ 'is-open': actionsOpen }"
          :aria-expanded="actionsOpen"
          title="更多操作"
          aria-label="更多操作"
          @click="actionsOpen = !actionsOpen"
        >
          <el-icon><MoreFilled /></el-icon>
        </button>

        <div class="header-right">
          <template v-if="authState.user">
            <!-- 额度电池 -->
            <el-popover
              ref="quotaPopoverRef"
              v-if="quotaInfo"
              placement="bottom"
              trigger="manual"
              :visible="popoverVisible"
              :width="180"
            >
              <template #reference>
                <div
                  class="quota-battery"
                  :class="{ 'quota-critical': quotaPercent < 10, 'quota-low': quotaPercent < 50, 'quota-unlimited': quotaInfo.unlimited }"
                  @mouseenter="onBatteryEnter"
                  @mouseleave="onBatteryLeave"
                >
                  <div class="battery-body">
                    <div class="battery-fill" :style="{ width: quotaPercent + '%' }"></div>
                    <span class="battery-text">{{ quotaInfo.unlimited ? '∞' : quotaPercent + '%' }}</span>
                  </div>
                  <div class="battery-cap"></div>
                </div>
              </template>
              <div class="quota-tooltip" @mouseenter="onPopoverContentEnter" @mouseleave="onBatteryLeave">
                <template v-if="quotaInfo.unlimited">
                  <div class="quota-row"><span>额度状态</span><span>无限制</span></div>
                </template>
                <template v-else>
                  <div class="quota-row"><span>总额度</span><span>{{ formatDuration(quotaInfo.total_seconds) }}</span></div>
                  <div class="quota-row"><span>已消耗</span><span>{{ formatDuration(quotaInfo.used_seconds || 0) }}</span></div>
                  <div v-if="quotaInfo.reserved_seconds" class="quota-row"><span>任务预占</span><span>{{ quotaInfo.reserved_seconds }} 秒</span></div>
                  <div class="quota-row quota-remaining"><span>剩余额度</span><span>{{ formatDuration(quotaInfo.remaining_seconds) }}</span></div>
                </template>
                <div class="quota-rules-link" @click="openQuotaRules">查看额度规则</div>
              </div>
            </el-popover>

            <!-- 额度规则弹窗 -->
            <el-dialog v-model="showQuotaRules" title="额度规则" width="520" class="quota-rules-dialog" :show-close="false" :lock-scroll="false" @closed="suppressPopover = false">
              <div class="rules-section">
                <h4 class="rules-title">用户额度对比</h4>
                <table class="rules-table">
                  <thead>
                    <tr><th></th><th>游客</th><th>正式用户</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>月度额度</td><td>1 小时</td><td>5 小时</td></tr>
                    <tr><td>单次时长上限</td><td>10 分钟</td><td>无限制</td></tr>
                    <tr><td>每日任务数</td><td>1 个</td><td>无限制</td></tr>
                  </tbody>
                </table>
              </div>
              <div class="rules-section">
                <h4 class="rules-title">ASR 引擎对比</h4>
                <table class="rules-table">
                  <thead>
                    <tr><th></th><th>豆包 ASR</th><th>y2w ASR</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>调用方式</td><td>云端 API（火山引擎）</td><td>本地部署（SenseVoice）</td></tr>
                    <tr><td>额度倍率</td><td>1.0x（1小时音频扣1小时额度）</td><td>0.1x（1小时音频仅扣6分钟额度）</td></tr>
                    <tr><td>识别准确率</td><td>更高（约高 2-3%）</td><td>良好，日常场景足够</td></tr>
                  </tbody>
                </table>
              </div>
              <template #footer>
                <el-button class="action-btn" @click="showQuotaRules = false">知道了</el-button>
              </template>
            </el-dialog>

            <el-dropdown trigger="click" @command="handleCommand">
              <span class="user-trigger">
                <!-- 手机上名字让位给这个头像图标（见下面的媒体查询）：
                     名字 + 用户类型标签 + 箭头在 360px 的页眉里放不下 -->
                <el-icon class="user-avatar"><User /></el-icon>
                <span class="user-name">{{ authState.user.display_name }}</span>
                <el-tag
                  class="user-type-tag"
                  :type="userTagType"
                  size="small"
                  effect="dark"
                  round
                >{{ userTypeLabel }}</el-tag>
                <el-icon><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item disabled>
                    <span class="dropdown-info">{{ authState.user.username }}</span>
                  </el-dropdown-item>
                  <el-dropdown-item divided command="profile">
                    <el-icon><User /></el-icon>个人主页
                  </el-dropdown-item>
                  <el-dropdown-item command="reviews">
                    <el-icon><DocumentChecked /></el-icon>我的审核
                  </el-dropdown-item>
                  <el-dropdown-item command="logout">
                    <el-icon><SwitchButton /></el-icon>退出登录
                  </el-dropdown-item>
                  <el-dropdown-item divided disabled>
                    <div class="dropdown-links">
                      <span class="dropdown-col"><a href="https://gitee.com/holawood/y2w" target="_blank">Gitee</a></span>
                      <span class="link-sep">|</span>
                      <span class="dropdown-col"><span class="share-copy" @click.stop="copyShare" title="点击复制分享文案">点我分享</span></span>
                    </div>
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
          <button v-else class="login-trigger" @click="goLogin">登录 / 注册</button>
        </div>
      </div>
    </header>

    <!-- 站内悬浮助手（登录页不出现） -->
    <AgentAssistant v-if="showAgent" />

    <!-- Main Content with page transition -->
    <main class="app-main" :class="{ 'app-main--full': !showHeader }">
      <router-view v-slot="{ Component }">
        <transition name="slide-fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, User, SwitchButton, Search, Compass, Collection, ChatDotRound, Brush, Select, MoreFilled } from '@element-plus/icons-vue'
import { authState, fetchCurrentUser, logout, requireLogin } from './utils/auth'
import { THEMES, themeState, setTheme } from './utils/theme'
import { loadCaptchaConfig } from './utils/captcha'
import api from './utils/api'
import ReadingHistoryPopover from './components/ReadingHistoryPopover.vue'
import AgentAssistant from './components/AgentAssistant.vue'

const router = useRouter()
const route = useRoute()
const globalSearch = ref('')
const feedbackUnread = ref(0)
let feedbackTimer = null

async function loadFeedbackUnread() {
  if (!authState.user || document.visibilityState === 'hidden') return
  try {
    const data = await api.get('/feedback/unread-count')
    feedbackUnread.value = data.unread_count || 0
  } catch (e) {
    console.error('Failed to load feedback unread count:', e)
  }
}

function startFeedbackPolling() {
  clearInterval(feedbackTimer)
  loadFeedbackUnread()
  feedbackTimer = setInterval(loadFeedbackUnread, 30000)
}

function onFeedbackRead() { loadFeedbackUnread() }
function onVisibilityChange() { if (document.visibilityState === 'visible') loadFeedbackUnread() }

// 额度信息
const quotaInfo = ref(null)
const showQuotaRules = ref(false)
const quotaPopoverRef = ref(null)
const popoverVisible = ref(false)
let popoverTimer = null

function onBatteryEnter() {
  if (showQuotaRules.value) return
  clearTimeout(popoverTimer)
  popoverTimer = setTimeout(() => {
    popoverVisible.value = true
    loadQuota()
  }, 200)
}

function onBatteryLeave() {
  clearTimeout(popoverTimer)
  popoverTimer = setTimeout(() => { popoverVisible.value = false }, 100)
}

function onPopoverContentEnter() {
  clearTimeout(popoverTimer)
}

function openQuotaRules() {
  popoverVisible.value = false
  showQuotaRules.value = true
}
const quotaPercent = computed(() => {
  if (!quotaInfo.value) return 0
  if (quotaInfo.value.unlimited) return 100
  if (!quotaInfo.value.total_seconds || quotaInfo.value.total_seconds <= 0) return 0
  const remaining = quotaInfo.value.remaining_seconds ?? quotaInfo.value.total_seconds - (quotaInfo.value.used_seconds || 0)
  return Math.max(0, Math.min(100, Math.floor((remaining / quotaInfo.value.total_seconds) * 100)))
})

function formatDuration(seconds) {
  if (seconds === undefined || seconds === null || seconds < 0) return '无限制'
  if (seconds === 0) return '0分钟'
  if (seconds >= 3600) {
    return (seconds / 3600).toFixed(1) + '小时'
  }
  return Math.round(seconds / 60) + '分钟'
}

let quotaRequest = 0
async function loadQuota() {
  const request = ++quotaRequest
  const userNo = authState.user?.user_no
  try {
    const data = await api.get('/user/quota')
    if (request === quotaRequest && userNo === authState.user?.user_no) quotaInfo.value = data
  } catch (e) {
    console.error('Failed to load quota:', e)
  }
}

function doGlobalSearch() {
  const q = globalSearch.value.trim()
  if (!q) return
  if (route.path === '/search') {
    router.replace({ path: '/search', query: { q } })
  } else {
    router.push({ path: '/search', query: { q } })
  }
}

watch(
  () => [route.path, route.query.q],
  ([path, query]) => {
    if (path === '/search') globalSearch.value = String(query || '')
  },
  { immediate: true },
)

function goLogin() {
  router.push({ name: 'Login', query: { redirect: route.fullPath } })
}

const showHeader = computed(() => route.name !== 'Login')
// 助手指需要登录用户（游客也算登录），登录页不显示
const showAgent = computed(() => !!authState.user && route.name !== 'Login')

const userTypeLabel = computed(() => {
  const map = { guest: '游客', user: '正式', admin: '管理员', top: 'TOP' }
  return map[authState.user?.user_type] || ''
})

const userTagType = computed(() => {
  const map = { guest: 'info', user: '', admin: 'warning', top: 'danger' }
  return map[authState.user?.user_type] || 'info'
})

const showPhoneBadge = computed(() => {
  const u = authState.user
  return u && u.user_type !== 'guest' && u.user_type !== 'top' && !u.phone_verified
})

const hideSearchOnMobile = computed(() => {
  const u = authState.user
  if (!u) return false
  return u.user_type === 'guest' || (u.user_type !== 'top' && !u.phone_verified)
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

/* ---------- 竖屏聚合按钮 ----------
   只控制 .header-actions 那一组展开与否。之所以能在「桌面/竖屏」之间只写一份模板：
   按钮的**排布**由 CSS 媒体查询决定（竖屏脱离页眉、绝对定位到下方），
   这个 ref 只管**开合**，与视口尺寸无关。

   只有登录后才收：未登录时那一组里只剩主题按钮，收起来等于用一个按钮换另一个。 */
const collapseActions = computed(() => !!authState.user)
const actionsOpen = ref(false)
const actionsToggleEl = ref(null)
const headerActionsEl = ref(null)

// 点了行内的按钮跳走之后要收起来，否则回来还开着
watch(() => route.path, () => { actionsOpen.value = false })

/* 点行外收起。这一行是浮在正文上方的，只能靠再点一次按钮才关会显得很糙。
   要判**两处**：开关按钮本身，以及这一行自己 —— 否则点按钮会先开再被这里关掉
   （同一次点击冒泡到 document），点行内按钮也会立刻收起、来不及触发跳转。 */
function onDocumentClick(e) {
  if (!actionsOpen.value) return
  if (actionsToggleEl.value?.contains(e.target)) return
  if (headerActionsEl.value?.contains(e.target)) return
  actionsOpen.value = false
}

/* ---------- 主题切换 ---------- */
const themePopover = ref(false)

function chooseTheme(id) {
  setTheme(id)          // 立即生效，写账号配置在后台进行
  themePopover.value = false
}

async function handleCommand(cmd) {
  if (cmd === 'profile') {
    router.push('/profile')
  } else if (cmd === 'reviews') {
    router.push('/reviews')
  } else if (cmd === 'logout') {
    try {
      await ElMessageBox.confirm('确定要退出登录吗？', '退出确认', {
        confirmButtonText: '退出',
        cancelButtonText: '取消',
        showClose: false,
        type: '',
        lockScroll: false,
        customClass: 'logout-confirm-box',
        cancelButtonClass: 'logout-confirm-cancel',
        confirmButtonClass: 'logout-confirm-danger',
      })
      await logout()
      ElMessage.success('已退出登录')
      router.push('/')
    } catch {
      // 取消
    }
  }
}

async function onUnauthorized(event) {
  authState.user = null
  quotaInfo.value = null
  feedbackUnread.value = 0
  clearInterval(feedbackTimer)
  if (router.currentRoute.value.name === 'Login') return
  const action = event.detail === '登录已过期' ? '登录状态已失效，继续操作' : '继续操作'
  await requireLogin(router, action)
}

// 监听 401 事件
onMounted(async () => {
  loadCaptchaConfig()

  // 等待用户登录完成后再加载额度信息
  if (!authState.loaded) {
    await fetchCurrentUser()
  }

  if (authState.user) {
    loadQuota()
    startFeedbackPolling()
  }

  window.addEventListener('feedback:read', onFeedbackRead)
  document.addEventListener('visibilitychange', onVisibilityChange)

  window.addEventListener('auth:unauthorized', onUnauthorized)
  document.addEventListener('click', onDocumentClick)
})

onUnmounted(() => {
  clearTimeout(popoverTimer)
  document.removeEventListener('click', onDocumentClick)
  clearInterval(feedbackTimer)
  window.removeEventListener('auth:unauthorized', onUnauthorized)
  window.removeEventListener('feedback:read', onFeedbackRead)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})

// 用户登录后自动加载额度（App.vue 不会因路由切换而重新挂载）
watch(() => authState.user, (newUser, oldUser) => {
  if (newUser?.user_no !== oldUser?.user_no) quotaInfo.value = null
  if (newUser) {
    loadQuota()
    startFeedbackPolling()
  } else {
    quotaInfo.value = null
    feedbackUnread.value = 0
    clearInterval(feedbackTimer)
  }
})
</script>

<style>
#app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* Header */
.app-header {
  background: var(--y2w-surface-1);
  border-bottom: 1px solid var(--y2w-glass-border);
  box-shadow:
    inset 0 1px 0 var(--y2w-bg-6),
    inset 0 -1px 0 var(--y2w-bg-2),
    0 1px 3px var(--y2w-shadow-color);
  display: flex;
  align-items: center;
  padding: 0 20px;
  height: 46px;
  position: sticky;
  top: 0;
  z-index: 10;
}

.header-content {
  display: flex;
  align-items: center;
  width: 100%;
  max-width: 1800px;
  margin: 0 auto;
}

.logo {
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.logo:hover {
  opacity: 0.8;
}
.logo-vortex {
  animation: spinSmooth 8s linear infinite;
}

.title {
  display: inline-flex;
  align-items: baseline;
  font-weight: 800;
  position: relative;
}
.title-char {
  font-size: 22px;
  line-height: 1;
  letter-spacing: -1px;
  transition: all var(--y2w-duration) var(--y2w-ease);
  position: relative;
}
.title-y {
  color: var(--y2w-text-w-90);
  font-size: 26px;
  z-index: 3;
  text-shadow: 0 0 20px var(--y2w-green-ring);
}
.title-2 {
  color: var(--y2w-green);
  font-size: 20px;
  z-index: 2;
  margin-left: -4px;
  margin-top: 2px;
  opacity: 0.85;
}
.title-w {
  color: var(--y2w-text-w-70);
  font-size: 18px;
  z-index: 1;
  margin-left: -3px;
  margin-top: 4px;
  opacity: 0.65;
}
.logo:hover .title-y {
  color: var(--y2w-text-h);
  text-shadow: 0 0 24px var(--y2w-green-ring-max);
}
.logo:hover .title-2 {
  opacity: 1;
  text-shadow: 0 0 12px var(--y2w-green-ring);
}
.logo:hover .title-w {
  opacity: 0.85;
  color: var(--y2w-green-light);
}

/* 左侧区域：Logo + 导航 */
.header-left {
  display: flex;
  align-items: center;
}

/* 全局搜索 */
.header-search-area {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  margin-right: 16px;
  flex-shrink: 0;
}
.header-search { width: 180px; flex-shrink: 0; }
.header-search .el-input__wrapper {
  background: var(--y2w-panel-bg-soft) !important;
  border: 1px solid var(--y2w-glass-border) !important;
  box-shadow:
    inset 0 2px 4px var(--y2w-shadow-color),
    inset 0 -1px 0 var(--y2w-bg-5) !important;
  border-radius: 20px !important;
}
.header-search .el-input__wrapper:hover {
  border-color: var(--y2w-border-strong) !important;
}
.header-search .el-input__wrapper.is-focus {
  border-color: var(--y2w-border-stronger) !important;
  box-shadow:
    inset 0 2px 4px var(--y2w-shadow-strong),
    inset 0 -1px 0 var(--y2w-bg-6) !important;
}
.header-search .el-input__inner { color: var(--y2w-text) !important; }

/* 导航菜单 */
.header-nav {
  display: flex;
  align-items: center;
  gap: 0;
  margin-left: 36px;
}
.nav-link {
  position: relative;
  padding: 6px 16px;
  font-size: 13px;
  font-weight: 500;
  font-family: var(--y2w-font);
  color: var(--y2w-text-muted);
  text-decoration: none;
  border-radius: 6px;
  transition: all 0.25s ease;
  background: transparent;
}
.nav-link:hover {
  color: var(--y2w-text-w-92);
  background: var(--y2w-bg-3);
  box-shadow: inset 0 1px 0 var(--y2w-bg-4);
}
.nav-link--active {
  color: var(--y2w-text-w-95);
  background: transparent;
}
.nav-link--active::after {
  content: '';
  position: absolute;
  bottom: 0;
  left: 16px;
  right: 16px;
  height: 3px;
  background: linear-gradient(90deg, transparent, var(--y2w-green), transparent);
  border-radius: 3px 3px 0 0;
  box-shadow: 0 0 12px var(--y2w-green-ring-max), 0 0 4px var(--y2w-green-ring);
  filter: blur(0.3px);
}
.nav-icon { display: none; }
.nav-text { display: inline; }

/* 右栏第一段：会被竖屏收起来的那组（主题 / 阅读历史 / 反馈）。
   桌面端它俩是连着的一排，所以 .header-right 用 margin-left 补上组间的 8px ——
   两段之间没有共同父元素可以挂 gap。 */
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* 右栏第二段：任何视口都留在页眉上的那组（额度电池 / 用户下拉 / 登录） */
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: 8px;
}

.feedback-header-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  color: var(--y2w-text);
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.feedback-header-btn:hover {
  color: var(--y2w-text-h);
  border-color: var(--y2w-green-border);
  background: var(--y2w-green-surface-soft);
}
.feedback-label { font-size: 12px; }
.feedback-header-badge {
  position: absolute;
  top: -7px;
  right: -7px;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  background: var(--y2w-green);
  color: var(--y2w-on-green);
  border: 2px solid var(--y2w-border-knock);
  font-size: 9px;
  font-weight: 700;
}

/* ---- 主题切换 ---- */
/* 与 .feedback-header-btn 同款：图标 + 中文名。原来是 28×28 的纯图标方块，
   改成带文字是因为竖屏聚合行是一整行、放得下；既然两个形态要共用一份模板，
   桌面端也一起带上文字，省得同一颗按钮两副面孔。 */
.theme-header-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  color: var(--y2w-text);
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.theme-header-btn:hover {
  color: var(--y2w-text-h);
  border-color: var(--y2w-green-border);
  background: var(--y2w-green-surface-soft);
}
.theme-label { font-size: 12px; }

/* ---- 竖屏聚合按钮 ----
   皮与 .theme-header-btn 同款（但它是个纯图标方块：它是开关，不是功能按钮，
   没有名字可标）。**默认 display:none** —— 只有竖屏媒体查询里才显示，
   所以桌面端它既不占位也进不了 tab 序列。 */
.header-actions-toggle {
  display: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  /* 它是页眉的逃生口 —— 页眉挤的时候 flex 默认会先把它压扁（实测 667px 下被压到
     16px），那就正好把唯一的出口挤没了。钉住不让缩。 */
  flex-shrink: 0;
  height: 28px;
  color: var(--y2w-text);
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.header-actions-toggle:hover,
.header-actions-toggle.is-open {
  color: var(--y2w-text-h);
  border-color: var(--y2w-green-border);
  background: var(--y2w-green-surface-soft);
}

.theme-panel-title {
  padding: 2px 8px 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--y2w-text-muted);
  letter-spacing: 0.04em;
}
.theme-option {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 7px 8px;
  text-align: left;
  color: var(--y2w-text);
  background: transparent;
  border: 1px solid transparent;
  border-radius: var(--y2w-r-sm);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.theme-option:hover { background: var(--y2w-bg-4); }
.theme-option.is-active {
  border-color: var(--y2w-green-border);
  background: var(--y2w-green-surface-soft);
}
/* 三格小样：底色 / 卡片 / 品牌色，让人不用挨个试就知道长什么样 */
.theme-swatch {
  display: flex;
  flex: none;
  width: 34px;
  height: 22px;
  overflow: hidden;
  border: 1px solid var(--y2w-border);
  border-radius: 4px;
}
.theme-swatch i { flex: 1; }
.theme-meta { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.theme-name { font-size: 13px; font-weight: 500; }
.theme-desc {
  font-size: 11px;
  line-height: 1.35;
  color: var(--y2w-text-muted);
}
.theme-option.is-active .theme-name { color: var(--y2w-green); }
.theme-check {
  flex: none;
  margin-left: auto;
  color: var(--y2w-green);
}

.user-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: var(--y2w-text);
  transition: color var(--y2w-duration) var(--y2w-ease);
}
.user-trigger:hover {
  color: var(--y2w-text-h);
}

/* 桌面端不出现 —— 那是手机（≤800 或横屏矮视口）专用的紧凑形态，见下面的媒体查询 */
.user-avatar {
  display: none;
}

.user-name {
  font-size: 14px;
  font-weight: 500;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-type-tag {
  font-size: 11px !important;
  padding: 0 6px !important;
  height: 20px !important;
  line-height: 18px !important;
}

.login-trigger {
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text);
  padding: 4px 14px;
  font-size: 13px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  box-shadow: inset 0 1px 0 var(--y2w-bg-4);
}
.login-trigger:hover {
  border-color: var(--y2w-green-border);
  color: var(--y2w-green);
  box-shadow: inset 0 1px 0 var(--y2w-bg-6);
}

/* 游客转正按钮 */
.upgrade-btn {
  background: var(--y2w-green-surface);
  border: 1px solid var(--y2w-green-border);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  white-space: nowrap;
  box-shadow: inset 0 1px 0 var(--y2w-green-glow);
}
.upgrade-btn:hover {
  background: var(--y2w-green-surface-hover);
  border-color: var(--y2w-green-border-hover);
  color: var(--y2w-text-h);
  box-shadow: inset 0 1px 0 var(--y2w-green-glow-strong);
}

.phone-badge-btn {
  background: var(--y2w-warning-2-bg);
  border: 1px solid var(--y2w-warning-2-border);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-warning-2);
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  white-space: nowrap;
  box-shadow: inset 0 1px 0 var(--y2w-warning-2-glow);
}
.phone-badge-btn:hover {
  background: var(--y2w-warning-2-bg-2);
  border-color: var(--y2w-warning-2-border-hover);
  color: var(--y2w-text-h);
  box-shadow: inset 0 1px 0 var(--y2w-warning-2-inset);
}

/* 额度电池 */
.quota-battery {
  display: flex;
  align-items: center;
  gap: 0;
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.quota-battery:hover {
  opacity: 0.85;
}

.battery-body {
  position: relative;
  width: 36px;
  height: 14px;
  border: 1.5px solid var(--y2w-border-max);
  border-radius: 3px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.battery-fill {
  position: absolute;
  left: 0;
  top: 0;
  height: 100%;
  background: var(--y2w-green);
  opacity: 0.6;
  transition: width 0.3s ease;
}

.battery-text {
  position: relative;
  z-index: 1;
  font-size: 9px;
  font-weight: 600;
  color: var(--y2w-text-w-90);
  text-shadow: 0 0 2px var(--y2w-shadow-opaque);
  line-height: 1;
  text-align: center;
  width: 100%;
  transform: translateY(0.5px);
}

.battery-cap {
  width: 2px;
  height: 6px;
  background: var(--y2w-bg-11);
  border-radius: 0 2px 2px 0;
  margin-left: 1px;
}

.quota-battery.quota-low .battery-fill {
  background: var(--y2w-warning-2);
}

.quota-battery.quota-critical .battery-fill {
  background: var(--y2w-danger-2);
}

.quota-battery.quota-unlimited .battery-fill {
  background: var(--y2w-green);
  opacity: 0.4;
}

.quota-tooltip {
  padding: 4px 0;
}
.quota-row {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  padding: 3px 0;
  font-size: 12px;
}
.quota-remaining {
  border-top: 1px solid var(--y2w-border-strong);
  margin-top: 4px;
  padding-top: 6px;
  color: var(--y2w-green);
  font-weight: 500;
}
.quota-rules-link {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--y2w-border-soft);
  font-size: 12px;
  color: var(--y2w-green);
  cursor: pointer;
  text-align: center;
}
.quota-rules-link:hover {
  color: var(--y2w-green-light);
}

.dropdown-info {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.dropdown-links {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  width: 100%;
  font-size: 12px;
  color: var(--y2w-text-muted);
}
.dropdown-col {
  text-align: center;
}
.dropdown-links a {
  color: var(--y2w-green);
}
.link-sep {
  color: var(--y2w-border);
  padding: 0 8px;
}
.share-copy {
  cursor: pointer;
  transition: color var(--y2w-duration) var(--y2w-ease);
}
.share-copy:hover {
  color: var(--y2w-green);
}

@keyframes spinSmooth {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}

/* Main */
.app-main {
  flex: 1;
  max-width: 1800px;
  margin: 0 auto;
  width: 100%;
  padding: 20px 20px 36px;
  position: relative;
  min-height: calc(100vh - 60px);
}
.app-main--full {
  max-width: 100%;
  padding: 0;
}

/* ---- Mobile: <= 640px ---- */
@media (max-width: 640px) {
  .nav-icon { display: inline-flex; font-size: 18px; }
  .nav-text { display: none; }
  .nav-link {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    padding: 6px 0;
    box-sizing: border-box;
  }
  .nav-link--active::after { left: 10px; right: 10px; }
  .header-nav { margin-left: 16px; }
  .header-search-area { gap: 6px; margin-right: 6px; }
  .header-search { width: 120px; }
  .hide-on-mobile { display: none !important; }
  .app-header { padding: 0 10px; }
  .user-name { max-width: 60px; }
  .user-type-tag { display: none; }
  .app-main { padding: 12px 10px 24px; }
  .feedback-header-btn { width: 28px; padding: 0; justify-content: center; }
  .feedback-label { display: none; }
}

/* ---- 页眉装不下时：主题 / 阅读历史 / 反馈 收进一个聚合按钮 ----
   做法是**只改排布，不重做按钮**：.header-actions 那一组脱离页眉的横向 flex，
   变成绝对定位到页眉正下方的一行。所以按钮本体一个没变，也没有第二份需要同步维护的
   模板 —— 开合只由 actionsOpen 控制。

   **额度电池与用户下拉不在这一组里**（它们在 .header-right，见上面的分栏注释）：
   这两个是任何时候都必须一眼看到的，收进二级菜单等于每次都要多点一下。

   页眉是 position:sticky，本身就是定位元素，所以这里的 top:100% 直接落到页眉下沿。
   左栏（logo + 导航）与中栏（游客转正 / 认证手机号）不受影响，照常留在页眉上。

   ---- 什么时候收：**窄** 或 **横屏的手机**，两个条件取或 ----

   1. max-width: 800px —— 竖屏手机（360~430）和窄窗口。这一条管竖屏。
   2. (orientation:landscape) and (max-height:500px) and (max-width:1024px)
      —— 横屏手机。**它们的宽度是 640~932，全都大于 800**，只按宽度一颗也够不着。
      但横屏手机有个比宽度更稳的特征：**矮**，高度只有 360~430。按高度认不用去
      枚举机型宽度，也不会有「下一个机型又超了」。后面那个 1024 是挡住「又宽又矮」
      的桌面窗口（1600×450 那种）—— 它宽度管够，不该被收。

   （原来只写了 (max-width:640px) and (orientation:portrait)，横屏整个漏在外面。
   两个条件取或之后也没有洞：窄竖屏窗口照样被第 1 条够到。）

   ---- 横屏为什么也得收：它看着「没溢出」，那是被压瘪换来的 ----

   横屏那一段本来走的是整套桌面页眉。它的右边界**一直在视口内**，所以只量
   「有没有溢出」会得出「装得下」的结论 —— 而真相是 flex 把按钮压小了。
   被压瘪的按钮右边界当然缩回视口内，那个指标根本看不见挤压。

   改成逐颗按钮量「实际宽 / 自然宽」（自然宽 = 把节点 clone 到一条不设宽的离屏
   flex 里量），844×390 下：

     主题 50/62   历史 52/66   反馈 51/63   用户名 133/145      ← 四颗全在挨压

   按钮里那个「图标 + 中文名」就是被挤成一团的样子。所以判断依据是
   「每颗按钮有没有到自己的自然宽」，不是右边界。

   ---- 为什么这一档还必须动用户名 ----

   光把那一组收走是**不够**的，这点容易想错：三颗按钮自然宽 208px，但 667px 下
   flex 早就把它们压瘪了，所以「聚合省下 216px」实际只兑现一小部分。
   真正占宽的是 .user-name 的 120px 上限 —— 换成头像（.user-name 藏起来、
   .user-avatar 露出来）才让得动；角色标签也跟着收（≤640 本来就收，这里对齐）。

   收完的实测（页眉右边界 / 视口，逐颗按钮都到自然宽）：
     · 390×844 竖屏  376/390      · 844×390  818/844
     · 640×360       624/640      · 896×414  870/896
     · 667×375       641/667      · 932×430  906/932
     · 736×414       710/736
   展开那一行（三颗按钮恢复「图标 + 中文名」）：行盒 225px，最靠右 918/932，
   不换行、三颗全是自然宽。
   1024×600 与 1280×800 走原来那套桌面页眉，逐项与改动前一致。 */
@media (max-width: 800px),
       (orientation: landscape) and (max-height: 500px) and (max-width: 1024px) {
  .user-avatar { display: inline-flex; font-size: 16px; }
  .user-name { display: none; }
  /* 名字让位给头像之后，这一格里只剩「角色标签」一处文字，而它正是 641~800 段
     唯一还会被压的东西：实测 667×375 下 .user-trigger 61/73，被压掉 12px。
     标签在 ≤640 本来就藏（见下面那条 max-width:640），这里把它对齐到同一档 ——
     角色在头像下拉里一直看得到，页眉上不值得为它把这一格撑到会变形的宽度。 */
  .user-type-tag { display: none; }
  .user-trigger { gap: 4px; }
  /* 聚合行在窄屏是一整行，宽度管够，所以行内按钮恢复成 PC 那种「图标 + 中文名」。
     ≤640px 那两条规则本来把它们压成 28px 的纯图标方块（挤在页眉上时是必要的）：
       App.vue               .feedback-header-btn { width:28px; padding:0; ... }
       ReadingHistoryPopover .history-header-btn  { width:28px; padding:0; ... }
     在行内要逐条还回去。只放回文字、不还尺寸的话，文字会被塞进 28px 的盒子里
     溢出 —— 看起来就是"挤压变形"。 */
  .header-actions.is-collapsed.is-open .theme-header-btn,
  .header-actions.is-collapsed.is-open .history-header-btn,
  .header-actions.is-collapsed.is-open .feedback-header-btn {
    width: auto;
    padding: 0 9px;
  }
  /* 历史那两条规则在 ReadingHistoryPopover.vue 里、选择器带 data-v 哈希，
     所以这里要写到三段才压得过它（App 的 <style> 不是 scoped，自身没有哈希）。 */
  .header-actions.is-collapsed.is-open .history-header-btn span,
  .header-actions.is-collapsed.is-open .feedback-label { display: inline; }
  /* 反过来，未登录时 .header-actions 没有「更多」可收、是平铺在页眉上的，
     那一态下页眉塞不下带文字的主题按钮，只留图标。 */
  .header-actions:not(.is-collapsed) .theme-label { display: none; }

  /* 只有登录后才收（collapseActions）；未登录时这一组只有一个主题按钮，
     不挂 .is-collapsed，于是照常平铺在页眉上 */
  .header-actions.is-collapsed { display: none; }
  .header-actions-toggle { display: inline-flex; margin-left: 8px; }

  .header-actions.is-collapsed.is-open {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    position: absolute;
    top: 100%;
    right: 8px;
    max-width: calc(100vw - 16px);
    box-sizing: border-box;
    padding: 8px;
    background: var(--y2w-surface-1);
    border: 1px solid var(--y2w-border-strong);
    border-radius: var(--y2w-r-md);
    box-shadow: 0 12px 32px var(--y2w-shadow-heavy-2);
    z-index: 11;
  }
}

/* ---- 手机竖屏的额外瘦身 ----
   上面那条已经把三颗按钮收走、用户名换成了头像，但竖屏只有 374px 可用
   （390 减去两侧 8px 内边距），光靠那一条仍差得远：差额主要压在搜索框（120px）、
   额度电池（39px）和导航文字上。所以这几处还要各自让一步 ——
   都是"缩"不是"藏"，图标和点击区都还在。

   横屏不走这一档 —— 它宽度够（640~932），聚合 + 头像之后就装下了，
   没必要把电池压成细条。 */
@media (max-width: 640px) and (orientation: portrait) {
  /* 四处各收一点，给下面的图标化腾地方 */
  .app-header { padding: 0 8px; }
  .header-nav { margin-left: 8px; }
  .nav-link { width: 32px; }

  /* 搜索框在竖屏一律让位。游客和未认证用户本来就已被 hideSearchOnMobile 隐掉，
     这里把认证手机号的用户也一并收掉 —— 120px 是页眉里最贵的一项。
     代价：手机竖屏上不能直接搜，得进列表页再搜。 */
  .header-search { display: none; }
  /* 搜索框没了，.header-search-area 在竖屏就是个空盒子，它那 6px 右边距成了死空间 */
  .header-search-area { margin-right: 0; }

  /* 额度电池 39px → 21px：只留电池条，百分比文字去掉。
     它本来就只在这一处显示，而细条本身仍然一眼能看出剩多少。 */
  .battery-body { width: 18px; height: 12px; }
  .battery-text { display: none; }
  .battery-cap { height: 5px; }
}
</style>

<!-- 非 scoped: el-dialog teleport 到 body -->
<style>
.rules-section { margin-bottom: 12px; }
.rules-section:first-child { margin-top: 8px; }
.rules-title {
  font-size: 13px; font-weight: 600; color: var(--y2w-text-h, var(--y2w-text-bright-2));
  margin: 0 0 10px;
}
.rules-table {
  width: 100%; border-collapse: collapse; font-size: 12px;
}
.rules-table th, .rules-table td {
  padding: 6px 10px; text-align: center;
  border: 1px solid var(--y2w-border-soft);
}
.rules-table th {
  background: var(--y2w-bg-3);
  color: var(--y2w-text-muted, var(--y2w-text-muted));
  font-weight: 500;
}
.rules-table td {
  color: var(--y2w-text);
}
.rules-table td:first-child {
  text-align: left; color: var(--y2w-text-muted, var(--y2w-text-muted));
  background: var(--y2w-bg-1);
}
.quota-rules-dialog .el-dialog__footer {
  text-align: center;
  padding-top: 0;
  padding-bottom: 0px;
}
.quota-rules-dialog .el-dialog__body {
  padding-bottom: 0;
}
@media (max-width: 640px) {
  .quota-rules-dialog {
    width: 92vw !important;
  }
  .rules-table th, .rules-table td {
    padding: 4px 6px;
    font-size: 11px;
  }
}
</style>
