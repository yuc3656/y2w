/**
 * 笔记阅读模式的偏好（字号 / 段落对齐 / 行宽 / 工具栏是否收起）。
 *
 * 与 theme.js 完全同构，理由也一样：
 *   1. 用户账号里的配置（GET /user/config）—— 权威值，跨设备生效
 *   2. localStorage —— 只是缓存，让打开浮层时立刻用对字号，不必等网络
 *   3. 代码里的默认值 —— 全新访客
 *
 * 后端不需要任何改动：/user/config/{key} 是通用 KV 表（user_config），
 * 没有键白名单，也不需要建表或迁移。
 *
 * 阅读偏好在首次打开时应用，优先复用本次登录的配置请求。
 */
import { reactive, watch } from 'vue'
import { authState } from './auth'
import { readUserConfig, rememberSetting, saveSetting } from './userConfig'

const STORAGE_KEY = 'y2w-note-reading'

/** 可选字号。步进式而不是自由输入，避免出现 13px / 29px 这种边界值。 */
export const FONT_STEPS = [14, 16, 18, 20, 22, 24, 28]
export const FONT_MIN = FONT_STEPS[0]
export const FONT_MAX = FONT_STEPS[FONT_STEPS.length - 1]
export const DEFAULT_FONT = 18

/* 分组标题（字号 / 对齐 / 行宽）已经从工具栏上去掉了，改由各自的 tooltip 承担 ——
   所以这几个 title 必须带上分组名，否则"左/中/右"和"宽/中/窄"两组单字按钮
   光看文字分不清谁管什么。 */
export const ALIGN_OPTIONS = [
  { value: 'left', label: '左', title: '段落对齐：靠左' },
  { value: 'center', label: '中', title: '段落对齐：居中' },
  { value: 'right', label: '右', title: '段落对齐：靠右' },
]

export const WIDTH_OPTIONS = [
  { value: 'wide', label: '宽', title: '行宽：整行铺满' },
  { value: 'medium', label: '中', title: '行宽：适中' },
  { value: 'narrow', label: '窄', title: '行宽：窄栏，适合长文' },
]

/** 落到最近的一个合法档位；脏值（含 undefined）退回默认字号。 */
export function normalizeFont(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return DEFAULT_FONT
  return FONT_STEPS.reduce((best, step) => (Math.abs(step - num) < Math.abs(best - num) ? step : best), FONT_STEPS[0])
}

export function normalizeAlign(value) {
  return ALIGN_OPTIONS.some(o => o.value === value) ? value : 'left'
}

export function normalizeWidth(value) {
  return WIDTH_OPTIONS.some(o => o.value === value) ? value : 'medium'
}

/** 只有真正的 true 才算收起。localStorage 里存的是 JSON，账号里存的是字符串。 */
export function normalizeCollapsed(value) {
  return value === true || value === 'true'
}

/* 阅读快捷栏停在哪一侧。只有两个合法值 —— 鼠标常年停在哪边就把栏放哪边，
   不允许停在中间，避免出现"半吊子"的位置。默认右侧：多数人的鼠标在右边，
   栏贴右缘时几乎不用横穿屏幕。 */
export const RAIL_SIDES = ['left', 'right']
export const DEFAULT_RAIL_SIDE = 'right'

export function normalizeRailSide(value) {
  return RAIL_SIDES.includes(value) ? value : DEFAULT_RAIL_SIDE
}

/* 偏好总表：stateKey → 账号配置键 + 归一化 + 远端值校验。
   写成一张表而不是几组平行映射，是因为下面 initNoteReading 要按同一套 key
   同时读写 state 与账号配置，拆成三份很容易漏掉某一项（加"工具栏收起"时就差点漏）。 */
const PREFS = {
  font: {
    remote: 'note_read_font',
    normalize: normalizeFont,
    remoteValid: (v) => {
      const num = Number(v)
      return Number.isFinite(num) && num >= FONT_MIN && num <= FONT_MAX
    },
  },
  align: {
    remote: 'note_read_align',
    normalize: normalizeAlign,
    remoteValid: (v) => ALIGN_OPTIONS.some(o => o.value === v),
  },
  width: {
    remote: 'note_read_width',
    normalize: normalizeWidth,
    remoteValid: (v) => WIDTH_OPTIONS.some(o => o.value === v),
  },
  toolbarCollapsed: {
    remote: 'note_read_toolbar',
    normalize: normalizeCollapsed,
    remoteValid: (v) => v === true || v === false || v === 'true' || v === 'false',
  },
  railSide: {
    remote: 'note_read_rail_side',
    normalize: normalizeRailSide,
    remoteValid: (v) => RAIL_SIDES.includes(v),
  },
}

const PREF_KEYS = Object.keys(PREFS)

/**
 * align 默认仍是 left：阅读模式只是换了个容器，默认观感不该跟笔记面板打架。
 * width 默认 medium —— 行宽才是"看久了不舒服"的主因，全屏下铺满整行明显更累。
 * toolbarCollapsed 默认 false（展开）：藏起来的入口等于不存在，得让用户先看见再自己收。
 * railSide 默认右侧：惯用右手的人鼠标多数时间在右边，放右边少一半横穿屏幕的操作；
 * 惯用左手或特殊场景可以一键换到左边（桌面和移动端都支持）。
 */
export const noteReadingState = reactive({
  font: DEFAULT_FONT,
  align: 'left',
  width: 'medium',
  toolbarCollapsed: false,
  railSide: DEFAULT_RAIL_SIDE,
  loaded: false,     // 是否已与账号配置对齐过
})

function normalizeAll(raw) {
  const next = {}
  for (const key of PREF_KEYS) next[key] = PREFS[key].normalize(raw?.[key])
  return next
}

export function fontStepIndex(font = noteReadingState.font) {
  return FONT_STEPS.indexOf(normalizeFont(font))
}

/** 读 localStorage。隐私模式下会抛异常，静默降级成默认值。 */
export function readCachedNoteReading() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return normalizeAll(raw ? JSON.parse(raw) : null)
  } catch {
    return normalizeAll(null)
  }
}

function writeCache() {
  try {
    const blob = {}
    for (const key of PREF_KEYS) blob[key] = noteReadingState[key]
    localStorage.setItem(STORAGE_KEY, JSON.stringify(blob))
  } catch {
    // 存不进就算了，下次打开用默认值
  }
}

/** 只读缓存，不发请求。打开浮层时同步调用，保证首帧字号、工具栏状态就是上次的。 */
export function applyNoteReading() {
  Object.assign(noteReadingState, readCachedNoteReading())
}

let initPromise = null
let initialized = false
watch(() => authState.user?.user_no, () => {
  initialized = false
  initPromise = null
  noteReadingState.loaded = false
}, { flush: 'sync' })

/**
 * 首次打开阅读模式时调用：先用缓存定住界面，再拉账号配置覆盖。
 * 失败（未登录 / 网络异常）保留缓存值，静默结束。
 *
 * **逐项**采纳远端值，而不是整包覆盖：账号里还没有的项必须保留本地（缓存）值，
 * 否则"本机调过字号、但账号还没存过这一项"的人一打开就被打回默认。
 * 缺的项顺手写上去，让这次选择跨设备生效 —— 与 theme.js 处理缺省主题的方式一致。
 */
export function initNoteReading() {
  applyNoteReading()
  if (initialized) return Promise.resolve()
  if (!initPromise) {
    /* 注意这里不能把 initNoteReading 本身写成 async：它要同步应用完缓存
       再返回 promise，写成 async 会把 applyNoteReading 也推到一个微任务之后，
       首帧就会先按上一次的字号渲染再跳一次。 */
    const request = (async () => {
      let config = null
      try {
        config = await readUserConfig()
      } catch {
        // 未登录或接口异常：整段跳过，保留缓存值
        config = null
      }
      try {
        if (config && typeof config === 'object') {
          const missing = []
          for (const key of PREF_KEYS) {
            const raw = config[PREFS[key].remote]
            if (PREFS[key].remoteValid(raw)) noteReadingState[key] = PREFS[key].normalize(raw)
            else missing.push(key)
          }
          writeCache()
          await Promise.all(missing.map(key => saveSetting(PREFS[key].remote, String(noteReadingState[key]))
            .catch(() => {})))
        }
      } finally {
        if (initPromise === request) {
          initialized = Boolean(config)
          noteReadingState.loaded = true
          initPromise = null
        }
      }
    })()
    initPromise = request
  }
  return initPromise
}

/**
 * 改一项或几项偏好。立即生效 + 写缓存，然后落盘到账号配置。
 * 写配置失败不回滚 —— 本地已经改好了，为一个后台同步失败把用户刚调好的
 * 字号（或刚收起的工具栏）弹回去是更糟的体验（同 theme.js 的取舍）。
 */
export async function setNoteReading(patch) {
  const next = normalizeAll({ ...noteReadingState, ...patch })
  const changed = PREF_KEYS.filter(key => next[key] !== noteReadingState[key])
  if (changed.length === 0) return
  Object.assign(noteReadingState, next)
  writeCache()
  await Promise.all(changed.map(key => saveSetting(PREFS[key].remote, String(next[key]))
    .catch(() => {})))
}

/**
 * 服务端已经改过阅读偏好时，只同步本地状态与缓存（**不再回写接口**）。
 *
 * 给站内助手用：update_my_settings 在服务端落库后，卡片带 client_apply 回来，
 * 调用这里让阅读浮层下次打开就是新字号/行宽。与 theme.js 的 applyRemoteTheme 同构。
 */
export function applyRemoteNoteReading(patch) {
  if (!patch || typeof patch !== 'object') return noteReadingState
  const next = normalizeAll({ ...noteReadingState, ...patch })
  for (const key of PREF_KEYS) {
    if (key in patch) rememberSetting(PREFS[key].remote, String(next[key]))
  }
  Object.assign(noteReadingState, next)
  writeCache()
  return next
}

/** 按档位加减字号，返回是否真的变了（到边界就返回 false，方便调用方放过快捷键）。 */export async function stepNoteReadingFont(delta) {
  const index = fontStepIndex()
  const nextIndex = Math.min(FONT_STEPS.length - 1, Math.max(0, index + delta))
  if (nextIndex === index) return false
  await setNoteReading({ font: FONT_STEPS[nextIndex] })
  return true
}

/** 收起 / 展开阅读工具栏（沉浸阅读用）。状态记在账号里，下次进来保持。 */
export async function toggleNoteReadingToolbar() {
  await setNoteReading({ toolbarCollapsed: !noteReadingState.toolbarCollapsed })
}
