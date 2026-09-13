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

        <!-- 右侧用户菜单 -->
        <div class="header-right">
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
import { ArrowDown, User, SwitchButton, Search, Compass, Collection, ChatDotRound, Brush, Select } from '@element-plus/icons-vue'
import { authState, fetchCurrentUser, logout, requireLogin } from './utils/auth'
import { THEMES, themeState, setTheme } from './utils/theme'
import { loadCaptchaConfig } from './utils/captcha'
import api from './utils/api'
import ReadingHistoryPopover from './components/ReadingHistoryPopover.vue'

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
  popoverTimer = setTimeout(() => { popoverVisible.value = true }, 200)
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
  if (!quotaInfo.value.total_seconds || quotaInfo.value.total_seconds <= 0) return 100
  const remaining = quotaInfo.value.total_seconds - (quotaInfo.value.used_seconds || 0)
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

async function loadQuota() {
  try {
    const data = await api.get('/user/quota')
    quotaInfo.value = data
  } catch (e) {
    console.error('Failed to load quota:', e)
    quotaInfo.value = null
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
})

onUnmounted(() => {
  clearInterval(feedbackTimer)
  window.removeEventListener('auth:unauthorized', onUnauthorized)
  window.removeEventListener('feedback:read', onFeedbackRead)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})

// 用户登录后自动加载额度（App.vue 不会因路由切换而重新挂载）
watch(() => authState.user, (newUser) => {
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

/* 右侧用户菜单 */
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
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
.theme-header-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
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

/* 手机竖屏空间有限：页眉只保留阅读历史入口，反馈仍可从桌面端访问。 */
@media (max-width: 640px) and (orientation: portrait) {
  .feedback-header-btn { display: none; }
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
