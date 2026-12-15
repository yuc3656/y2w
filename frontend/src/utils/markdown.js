/**
 * 笔记 Markdown 的共享渲染层。
 *
 * 抽出来的原因：同一份笔记内容要在两处渲染 —— 任务详情里的笔记面板
 * （TaskNotePanel，编辑态 MdEditor + 阅读态 MdPreview）和全屏阅读模式
 * （NoteReadingMode，独立 MdPreview）。这两处必须用**同一套**清洗规则和
 * 同一份 mermaid 配置，否则同一篇笔记在两种视图下会出现不同的安全边界或
 * 不同的图表配色。放在这里由两边共同 import，模块只求值一次。
 *
 * 这里刻意不放任何主题相关的令牌：`--md-theme-*` 那一层必须写在各自组件的
 * scoped 样式里（见 TaskNotePanel.vue / NoteReadingMode.vue 的同名注释，
 * 那条注释解释了为什么不能继承、也不能提到全局样式表）。
 */
import DOMPurify from 'dompurify'
import { config } from 'md-editor-v3'

/* ---------------- Mermaid ----------------
   取色一律从当前主题的令牌读，不用 mermaid 自带的 'default'/'dark' 调色板 ——
   后者是它自己的配色，跟我们的五套主题都对不上。
   只有 theme:'base' 会完整采纳下面这组 themeVariables。

   为什么用 config({ mermaidConfig }) 而不是自己调 mermaid.initialize 了事：
   md-editor-v3 在 theme prop 变化时会**用它自己写死的配置覆盖**我们的 ——
   dark 分支只给 { theme:'dark' }（连 fontSize 都没有），light 分支给一套写死的
   白灰变量。而 theme prop 翻转恰恰是唯一能让已渲染的图重画的途径（它内部会先清
   mermaid 缓存再重新 initialize），所以那个覆盖点必须接管。mermaidConfig 就是
   库为此留的钩子，默认是恒等函数。 */
function mermaidVars() {
  const cs = getComputedStyle(document.documentElement)
  const v = (n) => cs.getPropertyValue(n).trim()
  const text = v('--y2w-text')
  return {
    fontSize: '14px',
    background: v('--y2w-bg-card'),
    primaryColor: v('--y2w-bg-elevated'),
    primaryTextColor: text,
    primaryBorderColor: v('--y2w-border-light'),
    secondaryColor: v('--y2w-bg-hover'),
    secondaryTextColor: text,
    secondaryBorderColor: v('--y2w-border'),
    tertiaryColor: v('--y2w-bg-input'),
    tertiaryTextColor: text,
    tertiaryBorderColor: v('--y2w-border'),
    lineColor: v('--y2w-border-light'),
    textColor: text,
    titleColor: v('--y2w-text-h'),
    mainBkg: v('--y2w-bg-elevated'),
    nodeBorder: v('--y2w-border-light'),
    nodeTextColor: text,
    clusterBkg: v('--y2w-bg-elevated'),
    clusterBorder: v('--y2w-border'),
    edgeLabelBackground: v('--y2w-bg-card'),
    // 时序图
    actorBkg: v('--y2w-bg-elevated'),
    actorBorder: v('--y2w-border-light'),
    actorTextColor: text,
    actorLineColor: v('--y2w-border-light'),
    signalColor: v('--y2w-border-light'),
    signalTextColor: text,
    labelBoxBkgColor: v('--y2w-bg-elevated'),
    labelBoxBorderColor: v('--y2w-border-light'),
    labelTextColor: text,
    loopTextColor: text,
    noteBkgColor: v('--y2w-bg-hover'),
    noteBorderColor: v('--y2w-border-light'),
    noteTextColor: text,
    // 状态图 / 类图
    altBackground: v('--y2w-bg-hover'),
    // 饼图 / 象限图等，用品牌色打头
    pie1: v('--y2w-green'),
    pie2: v('--y2w-green-bright'),
    pie3: v('--y2w-border-light'),
    pie4: v('--y2w-warning'),
    // 用对比色画"当前/激活"节点，比全部同色可读
    activeTaskBkgColor: v('--y2w-bg-hover'),
    activeTaskBorderColor: v('--y2w-green-border'),
    doneTaskBkgColor: v('--y2w-bg-elevated'),
    doneTaskBorderColor: v('--y2w-border'),
  }
}

const MERMAID_MERGE = (cfg) => ({
  ...cfg,                                    // 保留库给的 startOnLoad 等
  theme: 'base',
  themeVariables: { ...cfg.themeVariables, ...mermaidVars() },
})

// md-editor-v3 在每次主题变化时同步 initialize，真正遇到图表时才 await render。
// 加载期间发生的主题切换也要生效，预览与阅读浮层共享同一个渲染器。
let mermaidOptions = MERMAID_MERGE({ startOnLoad: false })
let renderer
const mermaid = {
  initialize(options) {
    mermaidOptions = options
    renderer?.initialize(options)
  },
  async render(...args) {
    if (!renderer) {
      const { default: instance } = await import('mermaid')
      if (!renderer) {
        instance.initialize(mermaidOptions)
        renderer = instance
      }
    }
    return renderer.render(...args)
  },
}
config({
  editorExtensions: {
    mermaid: { instance: mermaid },
  },
  mermaidConfig: MERMAID_MERGE,
})

/**
 * 笔记内容清洗。mermaid 的 <svg>/<foreignObject> 会被 DOMPurify 拆坏，
 * 所以先把它们摘出来占位，清洗完再原样塞回去。
 *
 * 注意 ADD_ATTR 里有 'style'：这是笔记里允许内联 HTML 排版（例如
 * `<p style="text-align:center">`）的前提，去掉它会让用户手写的排版失效。
 */
export function sanitizeMarkdownHtml(html) {
  const mermaidSlots = []
  const doc = new DOMParser().parseFromString(html, 'text/html')
  doc.querySelectorAll('[class*="mermaid"]').forEach((el) => {
    if (el.classList.contains('md-editor-mermaid') && el.getAttribute('data-closed') === 'false') {
      el.removeAttribute('data-closed')
    }
    const idx = mermaidSlots.length
    mermaidSlots.push(el.outerHTML)
    el.replaceWith(`__MERMAID_SLOT_${idx}__`)
  })

  const clean = DOMPurify.sanitize(doc.body.innerHTML, {
    FORBID_TAGS: ['script', 'iframe', 'object', 'embed', 'form'],
    FORBID_ATTR: [/^on/i],
    ADD_TAGS: ['foreignObject'],
    ADD_ATTR: ['style', 'fill', 'stroke', 'transform', 'viewBox', 'xmlns'],
  })

  const withMermaid = clean.replace(
    /__MERMAID_SLOT_(\d+)__/g,
    (_match, idx) => mermaidSlots[Number(idx)] ?? '',
  )

  const template = document.createElement('template')
  template.innerHTML = withMermaid
  template.content.querySelectorAll('img').forEach((img) => {
    if (!/^https?:\/\//i.test(img.getAttribute('src') || '')) img.removeAttribute('src')
  })
  template.content.querySelectorAll('a').forEach((link) => {
    const href = link.getAttribute('href') || ''
    if (href && !href.startsWith('#') && !/^https?:\/\//i.test(href)) link.removeAttribute('href')
    link.setAttribute('rel', 'noopener noreferrer')
  })
  return template.innerHTML
}

/**
 * 两个 MdPreview 实例共用的展示型 props。主题必须由调用方传入（它是 computed，
 * 响应 <html data-theme>），其余固定值集中在这里，避免两处渲染风格漂移。
 */
export function notePreviewBindings(mdTheme) {
  return {
    language: 'zh-CN',
    theme: mdTheme,
    previewTheme: 'default',
    codeTheme: 'atom',
    sanitize: sanitizeMarkdownHtml,
    noKatex: true,
    showCodeRowNumber: true,
  }
}

/**
 * 生成带前缀的 mdHeadingId。
 *
 * 为什么阅读模式必须用前缀而笔记面板不用：mdHeadingId 决定标题的 DOM id，
 * 默认实现就是标题文字本身。阅读模式打开时，笔记面板的 MdPreview **仍然挂在
 * DOM 里**（阅读态那个），两处同名标题会产生重复 id；而 MdCatalog 是
 * `document.getElementById` 全局查找，会命中前面那个（可能被 v-show 隐藏的）
 * 标题，导致目录高亮和跳转都算错位置。阅读模式侧加前缀后，它的 id 在整个文档
 * 里唯一，查找必然落在自己身上。
 *
 * 面板侧不加前缀，是为了不破坏笔记里已有的 `[文字](#标题)` 站内锚点 ——
 * 那些锚点依赖"id 就是标题文字"。代价是阅读模式内部这类锚点跳不了（前缀不同），
 * 属于可接受的小损失。
 *
 * 标题文字里的空白会被替换成 '-'：id 属性按 HTML 规范不允许含空白字符。
 */
export function makeHeadingId(prefix) {
  return ({ text, index }) => `${prefix}${index}-${String(text).replace(/\s+/g, '-')}`
}
