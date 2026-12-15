/**
 * 全局主题状态
 *
 * 与 auth.js 一样用 Vue 3 reactive 简易状态管理，不引 Pinia/Vuex。
 *
 * 三条取值路径，优先级从高到低：
 *   1. 用户账号里的配置（GET /user/config 的 theme 项）—— 权威值，跨设备生效
 *   2. localStorage —— 只是首屏防闪的缓存，让 index.html 里的内联脚本能同步读到
 *   3. DEFAULT_THEME —— 全新访客
 *
 * localStorage 之所以不能省：内联脚本必须在 <head> 里**同步**跑完，而那时
 * 网络请求还没发出去。等 /user/config 回来再改 data-theme 会看到一次明显闪白。
 * 所以 localStorage 是缓存不是存储，账号配置回来后如果对不上，以账号为准覆盖。
 */
import { reactive } from 'vue'
import { readUserConfig, rememberSetting, saveSetting } from './userConfig'

const STORAGE_KEY = 'y2w-theme'
const CONFIG_KEY = 'theme'
/** 全新访客（以及 account 里没存过主题的人）拿到的外观。改这里等于改产品的第一屏。 */
export const DEFAULT_THEME = 'graphite'

/**
 * 五套主题。id 必须与 tokens.css 里 html[data-theme="..."] 的选择器一致；
 * swatch 三个色块依次是 背景 / 卡片 / 品牌色，用于切换入口的预览小样。
 * dark 标记该主题属于暗色系 —— 我们自己只用它做样式判断，md-editor-v3 和
 * mermaid 这类"自带明暗两套配色"的第三方层则靠它选分支（见 isDarkTheme）。
 */
export const THEMES = [
  { id: 'night', label: '暗夜', desc: '纯黑背景，绿色点缀。对比最强烈。', dark: true, swatch: ['#000000', '#1E1E1E', '#2ADB5C'] },
  { id: 'graphite', label: '石墨', desc: '中性深灰替代纯黑，收敛极端对比，久看更省力。', dark: true, swatch: ['#1B1D20', '#24272B', '#2ADB5C'] },
  { id: 'read', label: '阅读', desc: '暖米纸感，降低屏幕反光，适合长时间阅读长文。', dark: false, swatch: ['#F5F1E8', '#FDFBF6', '#197A3C'] },
  { id: 'eyecare', label: '护眼', desc: '豆沙绿淡彩底色，经典护眼配色，缓解干涩。', dark: false, swatch: ['#E0EAE0', '#F1F7F1', '#17703A'] },
  { id: 'light', label: '亮白', desc: '中性亮色，干净无偏色。适合白天明亮环境。', dark: false, swatch: ['#F7F8FA', '#FFFFFF', '#16803C'] },
]

const VALID = new Set(THEMES.map((t) => t.id))

export const themeState = reactive({
  current: DEFAULT_THEME,
  loaded: false,        // 是否已与账号配置对齐过
})

/** 主题 id 是否合法，非法一律退回默认，避免脏值把页面变成无样式状态 */
export function normalizeTheme(id) {
  return VALID.has(id) ? id : DEFAULT_THEME
}

/**
 * 该主题是否属于暗色系。默认参数读当前主题。
 *
 * 存在的意义是给**第三方层**选分支：md-editor-v3 的 `theme` prop、mermaid 的
 * initialize，都只有 dark/light 两档，它们读不到我们的令牌，只能靠这个布尔。
 * 我们自己写的样式一律直接用 var(--y2w-*)，不要调它 —— 那会把五套主题压成两套。
 *
 * 未知 id 先经 normalizeTheme 落到默认主题，再取它的 dark 标记 —— 也就是跟着默认走，
 * 默认改成浅色，这里对脏值就返回 false。
 */
export function isDarkTheme(id = themeState.current) {
  return THEMES.find((t) => t.id === normalizeTheme(id))?.dark !== false
}

/** 读 localStorage 缓存。隐私模式下 localStorage 会抛异常，静默降级。 */
export function readCachedTheme() {
  try {
    return normalizeTheme(localStorage.getItem(STORAGE_KEY) || DEFAULT_THEME)
  } catch {
    return DEFAULT_THEME
  }
}

function writeCachedTheme(id) {
  try {
    localStorage.setItem(STORAGE_KEY, id)
  } catch {
    // 存不进就算了，只是下次首屏会闪一下
  }
}

/** 把主题写到 DOM 上。只改一个属性，其余全部由 tokens.css 的选择器接管。 */
export function applyTheme(id) {
  const next = normalizeTheme(id)
  themeState.current = next
  document.documentElement.setAttribute('data-theme', next)
  // 移动端地址栏 / 状态栏配色跟随主题
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', THEMES.find((t) => t.id === next)?.swatch[0] || '#000000')
}

/**
 * 切换主题。立即生效（不等网络），然后落盘到账号配置。
 * 写配置失败不回滚 —— 本地已经切好了，下次进来还是这个主题，
 * 为一个后台同步失败把界面弹回去对用户是更糟的体验。
 */
export async function setTheme(id) {
  const next = normalizeTheme(id)
  if (next === themeState.current) return
  applyTheme(next)
  writeCachedTheme(next)
  try {
    await saveSetting(CONFIG_KEY, next)
  } catch {
    // 未登录 / 网络失败：本地生效即可，不打扰用户
  }
}

/**
 * 服务端已经把主题写进账号配置时，只同步本地状态与缓存（**不再回写接口**）。
 *
 * 给站内助手用：助手的 update_my_settings 工具在服务端落库后，会带一张卡片回来，
 * 卡片调用这里让页面当场变色。不走 setTheme 是因为那会再 PUT 一次同一份值，
 * 而且 setTheme 在值相同时会直接 return —— 页面上就看不到变化了。
 */
export function applyRemoteTheme(id) {
  const next = normalizeTheme(id)
  applyTheme(next)
  writeCachedTheme(next)
  rememberSetting(CONFIG_KEY, next)
  return next
}

// 冷启动先应用本地主题，路由确认登录身份后再同步。
export function initTheme() {
  applyTheme(readCachedTheme())
}

export async function syncAccountTheme() {
  try {
    const config = await readUserConfig()
    if (!config) return
    const remote = config?.[CONFIG_KEY]
    if (remote && VALID.has(remote)) {
      applyTheme(remote)
      writeCachedTheme(remote)
    } else if (remote === undefined || remote === null) {
      // 账号里还没存过主题：把当前缓存值写上去，让这次选择跨设备生效
      await saveSetting(CONFIG_KEY, themeState.current)
    }
  } catch {
    // 未登录或接口异常，用缓存值
  } finally {
    themeState.loaded = true
  }
}
