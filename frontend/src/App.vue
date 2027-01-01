<template>
  <div id="app-layout">
    <!-- Header（登录页不显示） -->
    <header v-if="showHeader" class="app-header">
      <div class="header-content">
        <div class="header-left">
          <router-link class="logo ink-brand" to="/" aria-label="Y2W 首页" />
          <!-- 导航菜单 -->
          <nav class="header-nav">
            <router-link to="/" aria-label="转写" class="nav-link" active-class="nav-link--active">
              <svg class="nav-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 10v4m4.5-9v14M12 2v20m4.5-16v12M21 9v6"/></svg>
              <span class="nav-text">转写</span>
            </router-link>
            <router-link to="/library" aria-label="文集" class="nav-link" active-class="nav-link--active">
              <el-icon class="nav-icon"><Collection /></el-icon>
              <span class="nav-text">文集</span>
            </router-link>
            <a class="hub-link" :href="hubUrl" aria-label="CreateHubs 作品展厅（新标签页打开）"
              target="_blank" rel="noopener noreferrer">
              <svg width="22" height="22" viewBox="0 0 40 40" fill="currentColor" aria-hidden="true">
                <path v-for="n in 16" :key="n" :transform="`rotate(${n * 22.5} 20 20)`"
                  d="M19.5 14.6C18.2 10.1 14.4 4.3 11 2.8L16.4 1C19.4 4.5 21.2 10.5 21 14.5Z" />
              </svg>
              <span class="hub-hint" aria-hidden="true">
                <b>CreateHubs</b> 作品展厅
                <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
                  <path d="M4 16 16 4M5 4h11v11" />
                </svg>
              </span>
            </a>
            <router-link to="/search" class="nav-link mobile-find" active-class="nav-link--active" aria-label="搜索文档">
              <el-icon><Search /></el-icon>
            </router-link>
          </nav>
        </div>

        <!-- 搜索区域：按钮 + 搜索框，整体右对齐 -->
        <div class="header-search-area">
          <div class="header-search">
            <el-input ref="searchBox" v-model="globalSearch" aria-keyshortcuts="/" aria-label="搜索文档" placeholder="搜索文档或关键词" size="small" clearable class="header-search-input" autocomplete="off" @keyup.enter="doGlobalSearch">
              <template #prefix><el-icon :size="15"><Search /></el-icon></template>
              <template #suffix><kbd v-if="!globalSearch" class="finder-shortcut" aria-hidden="true">/</kbd></template>
            </el-input>
          </div>
        </div>

        <!-- 右侧分两段，桌面端连着排成一排，手机上待遇不同：

             .header-actions —— 主题 / 阅读历史 / 反馈。手机（竖屏与横屏）整组收进
             「更多」按钮拉出的下行（.header-actions.is-collapsed.is-open）。
             .header-right  —— 额度头像 / 登录。**任何时候都留在页眉上**：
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
             … 更多 | 个人中心 —— 个人中心永远是最右一个。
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
            <AccountMenu
              :key="authState.user.user_no"
              :user="authState.user"
              :quota="quotaInfo"
              @refresh="loadQuota"
              @command="handleCommand"
            />

            <!-- 顶栏的 backdrop-filter 会限制固定定位的遮罩，弹窗需挂到 body。 -->
            <el-dialog v-model="showQuotaRules" title="额度规则" width="520" class="quota-rules-dialog"
              append-to-body align-center destroy-on-close :show-close="false">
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
                <el-button type="primary" @click="showQuotaRules = false">知道了</el-button>
              </template>
            </el-dialog>

          </template>
          <button v-else class="login-trigger" @click="goLogin">登录 / 注册</button>
        </div>
      </div>
    </header>

    <!-- 站内悬浮助手（登录页不出现） -->
    <AgentAssistant v-if="showAgent" ref="assistant" />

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
import { computed, onMounted, onUnmounted, provide, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Collection, ChatDotRound, Brush, Select, MoreFilled } from '@element-plus/icons-vue'
import { authState, logout, requireLogin } from './utils/auth'
import { THEMES, themeState, setTheme } from './utils/theme'
import { loadCaptchaConfig } from './utils/captcha'
import { useAccountSummary } from './composables/useAccountSummary'
import AccountMenu from './components/AccountMenu.vue'
import ReadingHistoryPopover from './components/ReadingHistoryPopover.vue'
import AgentAssistant from './components/AgentAssistant.vue'

const router = useRouter()
const route = useRoute()
const globalSearch = ref('')
const { feedbackUnread, quotaInfo, loadQuota } = useAccountSummary()
const showQuotaRules = ref(false)

const searchBox = ref(null)
function focusSearch(event) {
  if (event.key !== '/' || event.ctrlKey || event.altKey || event.metaKey || event.defaultPrevented || event.isComposing) return
  if (event.target?.isContentEditable || event.target?.closest?.('input,textarea,select,[role="dialog"],.cm-editor')) return
  if (document.body.matches('.agent-open,.note-reading-open,.el-popup-parent--hidden') || !searchBox.value?.input?.offsetWidth) return
  event.preventDefault()
  searchBox.value.focus()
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

const hubUrl = ['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '3000'
  ? 'http://' + location.hostname + ':5000/?from=y2w'
  : 'https://private.ai-y2w.com/?from=y2w'

const showHeader = computed(() => route.name !== 'Login')
// 助手指需要登录用户（游客也算登录），登录页不显示
const assistant = ref(null)
provide('siteAssistant', assistant)
const showAgent = computed(() => !!authState.user && route.name !== 'Login')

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
watch(() => route.path, () => {
  actionsOpen.value = false
  showQuotaRules.value = false
})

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
  if (cmd === 'rules') {
    showQuotaRules.value = true
  } else if (cmd === 'profile') {
    router.push('/profile')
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
  if (router.currentRoute.value.name === 'Login') return
  const action = event.detail === '登录已过期' ? '登录状态已失效，继续操作' : '继续操作'
  await requireLogin(router, action)
}

// 监听 401 事件
onMounted(() => {
  loadCaptchaConfig()
  window.addEventListener('auth:unauthorized', onUnauthorized)
  document.addEventListener('click', onDocumentClick)
  document.addEventListener('keydown', focusSearch)
})

onUnmounted(() => {
  document.removeEventListener('click', onDocumentClick)
  document.removeEventListener('keydown', focusSearch)
  window.removeEventListener('auth:unauthorized', onUnauthorized)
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
  font-weight: 400;
  letter-spacing: .05em;
  font-family: var(--y2w-font);
  color: var(--y2w-text-muted);
  text-decoration: none;
  border-radius: 6px;
  transition: color .22s ease;
}
.nav-link:hover, .nav-link--active {
  color: var(--y2w-text-h);
}
.nav-link--active {
  font-weight: 600;
}
.nav-link--active::after {
  content: '';
  position: absolute;
  bottom: 2px;
  left: 50%;
  transform: translateX(-50%);
  width: 20px;
  height: 2px;
  border-radius: 2px;
  background: currentColor;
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

/* 右栏第二段：任何视口都留在页眉上的那组（额度头像 / 登录） */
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
  .header-nav { margin-left: 16px; }
  .header-search-area { gap: 6px; margin-right: 6px; }
  .header-search { width: 120px; }
  .hide-on-mobile { display: none !important; }
  .app-header { padding: 0 10px; }
  .app-main { padding: 12px 10px 24px; }
  .feedback-header-btn { width: 28px; padding: 0; justify-content: center; }
  .feedback-label { display: none; }
}

/* 窄屏及横屏手机只折叠主题、阅读历史与反馈，额度头像始终留在顶栏。 */
@media (max-width: 800px),
       (orientation: landscape) and (max-height: 500px) and (max-width: 1024px) {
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

@media (max-width: 640px) and (orientation: portrait) {
  /* 四处各收一点，给下面的图标化腾地方 */
  .app-header { padding: 0 8px; }
  .header-nav { margin-left: 8px; }
  .nav-link { width: 32px; }

  .header-search { display: none; }
  /* 搜索框没了，.header-search-area 在竖屏就是个空盒子，它那 6px 右边距成了死空间 */
  .header-search-area { margin-right: 0; }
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
.el-dialog.quota-rules-dialog {
  background: var(--y2w-bg-card) !important;
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 32px);
  max-height: calc(100dvh - 32px);
}
.quota-rules-dialog .el-dialog__footer {
  text-align: center;
  padding: 8px 0 0;
}
.quota-rules-dialog .el-dialog__footer button {
  min-width: 108px;
  height: 38px;
}
.quota-rules-dialog .el-dialog__body {
  overflow: auto;
  overscroll-behavior: contain;
  padding-bottom: 0;
}
@media (max-width: 640px) {
  .quota-rules-dialog {
    width: 92vw !important;
  }
  .rules-table { table-layout: fixed; overflow-wrap: anywhere; }
  .rules-table th:first-child { width: 27%; }
  .rules-table th, .rules-table td {
    padding: 6px 4px;
    font-size: 12px;
  }
}
</style>
