<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="note-reading"
      :class="[
        `is-align-${noteReadingState.align}`,
        `is-width-${noteReadingState.width}`,
        { 'has-rail': railAvailable },
      ]"
      :style="{ '--nr-fs': `${noteReadingState.font}px` }"
      role="dialog"
      aria-modal="true"
      aria-label="笔记阅读模式"
    >
      <div class="nr-progress" aria-hidden="true">
        <span :style="{ transform: `scaleX(${progress})` }"></span>
      </div>

      <header class="nr-bar" :class="{ 'is-tools-collapsed': noteReadingState.toolbarCollapsed }">
        <div class="nr-head">
          <span class="nr-badge">阅读模式</span>
          <strong class="nr-name" :title="title">{{ title }}</strong>
          <span v-if="noteCount > 1" class="nr-count">{{ noteIndex }} / {{ noteCount }}</span>
        </div>

        <div v-show="!noteReadingState.toolbarCollapsed" class="nr-tools">
          <div class="nr-group" role="group" aria-label="正文字号">
            <button
              class="nr-btn nr-btn-font"
              type="button"
              title="缩小字号（快捷键 -）"
              :disabled="fontStepIndex(noteReadingState.font) === 0"
              @click="changeFont(-1)"
            >A－</button>
            <span
              class="nr-readout"
              :title="`正文字号 ${noteReadingState.font}px（快捷键 + / -）`"
            >{{ noteReadingState.font }}px</span>
            <button
              class="nr-btn nr-btn-font"
              type="button"
              title="放大字号（快捷键 +）"
              :disabled="fontStepIndex(noteReadingState.font) === FONT_STEPS.length - 1"
              @click="changeFont(1)"
            >A＋</button>
          </div>

          <div class="nr-group" role="group" aria-label="段落对齐">
            <button
              v-for="opt in ALIGN_OPTIONS"
              :key="opt.value"
              class="nr-btn"
              :class="{ 'is-on': noteReadingState.align === opt.value }"
              type="button"
              :title="opt.title"
              :aria-pressed="noteReadingState.align === opt.value"
              @click="setNoteReading({ align: opt.value })"
            >{{ opt.label }}</button>
          </div>

          <div class="nr-group" role="group" aria-label="行宽">
            <button
              v-for="opt in WIDTH_OPTIONS"
              :key="opt.value"
              class="nr-btn"
              :class="{ 'is-on': noteReadingState.width === opt.value }"
              type="button"
              :title="opt.title"
              :aria-pressed="noteReadingState.width === opt.value"
              @click="setNoteReading({ width: opt.value })"
            >{{ opt.label }}</button>
          </div>

          <button
            v-if="!railAvailable"
            class="nr-btn nr-btn-catalog"
            type="button"
            title="笔记目录"
            :aria-expanded="catalogOpen"
            @click="toggleCatalog"
          >目录</button>
          <button
            class="nr-btn nr-btn-exit"
            type="button"
            title="退出阅读模式（Esc）"
            @click="close"
          >退出</button>
        </div>

        <!-- 折叠开关本身永不隐藏：它是收起来之后唯一能回到工具组的入口。
             图标方向按"右侧抽屉"的惯例：展开时指右（点了往右收），收起时指左。 -->
        <button
          class="nr-btn nr-tools-toggle"
          type="button"
          :title="noteReadingState.toolbarCollapsed
            ? '展开工具（快捷键 t）'
            : '收起工具，专注阅读（快捷键 t）'"
          :aria-expanded="!noteReadingState.toolbarCollapsed"
          @click="toggleNoteReadingToolbar"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path :d="noteReadingState.toolbarCollapsed ? 'm15 18-6-6 6-6' : 'm9 18 6-6-6-6'" />
          </svg>
          <span>{{ noteReadingState.toolbarCollapsed ? '工具' : '收起' }}</span>
        </button>
      </header>

      <div
        ref="scrollRef"
        class="nr-scroll"
        tabindex="-1"
        @scroll.passive="onScroll"
      >
        <article class="nr-doc">
          <MdPreview
            :editor-id="previewId"
            v-bind="previewBindings"
            :model-value="content"
            :md-heading-id="headingId"
          />
        </article>
      </div>

      <footer v-if="noteCount > 1" class="nr-pager">
        <button
          class="nr-btn nr-btn-pager"
          type="button"
          :disabled="noteIndex <= 1"
          @click="$emit('prev-note')"
        >← 上一篇笔记</button>
        <span class="nr-pager-pos">{{ noteIndex }} / {{ noteCount }}</span>
        <button
          class="nr-btn nr-btn-pager"
          type="button"
          :disabled="noteIndex >= noteCount"
          @click="$emit('next-note')"
        >下一篇笔记 →</button>
      </footer>

      <button
        v-if="catalogOpen"
        class="nr-cat-backdrop"
        type="button"
        aria-label="关闭笔记目录"
        @click="catalogOpen = false"
      ></button>
      <aside v-if="catalogOpen" class="nr-cat" aria-label="笔记目录">
        <header class="nr-cat-head">
          <div>
            <strong>笔记目录</strong>
            <span>点击标题快速定位</span>
          </div>
          <button type="button" title="关闭笔记目录" aria-label="关闭笔记目录" @click="catalogOpen = false">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
          </button>
        </header>
        <div class="nr-cat-body">
          <MdCatalog
            v-if="catalogHasHeadings"
            :editor-id="previewId"
            :md-heading-id="headingId"
            :scroll-element="scrollRef"
            :theme="mdTheme"
            :offset-top="16"
            :scroll-element-offset-top="0"
            :catalog-max-depth="4"
          />
          <div v-else class="nr-cat-empty">
            <span>本篇笔记暂无目录</span>
            <small>添加 Markdown 标题后会自动生成</small>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, getCurrentInstance, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { MdCatalog, MdPreview } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import { isDarkTheme } from '../utils/theme.js'
import { makeHeadingId, notePreviewBindings } from '../utils/markdown.js'
import {
  ALIGN_OPTIONS,
  FONT_STEPS,
  WIDTH_OPTIONS,
  fontStepIndex,
  initNoteReading,
  noteReadingState,
  setNoteReading,
  stepNoteReadingFont,
  toggleNoteReadingToolbar,
} from '../utils/noteReading.js'

/**
 * 全屏阅读模式（只针对笔记）。
 *
 * 三条设计决定，都是踩过的坑倒推出来的：
 *
 * 1. **Teleport 到 body + 自己一套 MdPreview**，不是把笔记面板的预览用 CSS
 *    "提升"成全屏。原因有两层：`.result-card` 挂着 fadeSlideUp 动画，动画期间
 *    的 transform 会给 fixed 后代创建包含块（style.css 里那条
 *    `body.note-editor-is-fullscreen .result-card` 兜底就是为此存在）；而且
 *    Teleport 之后整个浮层与页面 DOM 层级彻底解耦，不受任何祖先的 overflow /
 *    transform / backdrop-filter 影响。
 *    代价是第二个预览实例 —— 用带前缀的 mdHeadingId 隔离标题 id，
 *    见 utils/markdown.js 的 makeHeadingId。
 *
 * 2. **z-index 取 1000**：要压过全部应用内层级（页眉 11、阅读快捷栏 60、
 *    笔记目录 70、移动端侧栏 80），但必须**低于 Element Plus 的弹层基线 2000**
 *    —— 否则 ElMessageBox 这类确认框会被浮层盖住；也低于 md-editor-v3 自带的
 *    编辑器全屏 10000，两者互斥使用（编辑态不给入口）。
 *
 * 3. **对齐不继承**：text-align 是继承属性，直接打在 .md-editor-preview 上会
 *    连带把代码块、表格单元格、公式一起搅乱，所以只对段落级元素（p/h1-h6/
 *    blockquote/li/figcaption）逐个生效，代码与表格保持原样。
 */

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: '' },
  content: { type: String, default: '' },
  noteIndex: { type: Number, default: 1 },
  noteCount: { type: Number, default: 1 },
  /* 任务是从文档集进来的，左侧本来就有阅读快捷栏（它带"笔记目录"入口）。
     这种时候工具栏不再重复放"目录"按钮，目录抽屉也要给那条栏让出宽度。 */
  railAvailable: { type: Boolean, default: false },
})

const emit = defineEmits(['update:open', 'prev-note', 'next-note'])

const mdTheme = computed(() => (isDarkTheme() ? 'dark' : 'light'))
const previewBindings = computed(() => notePreviewBindings(mdTheme.value))

/* 阅读模式的预览实例必须与笔记面板的实例区分开，标题 id 也要加前缀 ——
   两者会同时存在于 DOM 里（面板那个只是被浮层盖住，并没有卸载）。
   id 用组件的 uid 派生：它在整个应用里唯一，且实例生命周期内不变
   （每次重算都会让 MdCatalog 的 getElementById 找不到标题）。 */
const previewId = `note-reading-preview-${getCurrentInstance()?.uid ?? 0}`
const headingId = makeHeadingId(`${previewId}-`)

const scrollRef = ref(null)
const progress = ref(0)
const catalogOpen = ref(false)
const catalogHasHeadings = ref(false)
let lastActiveElement = null

function close() {
  emit('update:open', false)
}

async function changeFont(delta) {
  await stepNoteReadingFont(delta)
  // 字号变化会改变整个文档高度，滚动比例需要重算
  await nextTick()
  updateProgress()
}

function updateProgress() {
  const el = scrollRef.value
  if (!el) return
  const scrollable = el.scrollHeight - el.clientHeight
  progress.value = scrollable > 8 ? Math.min(1, Math.max(0, el.scrollTop / scrollable)) : 0
}

/* 滚动时更新进度条。
   这里**故意不用 requestAnimationFrame 节流**：浏览器本来就把 scroll 事件对齐到帧，
   再包一层 rAF 只会引入一个"帧不来就不更新"的依赖（后台标签页、无头虚拟时钟下
   都会停更）。计算本身只有三次 DOM 读取加一次赋值，直接做更简单也更可靠。 */
function onScroll() {
  updateProgress()
}

async function toggleCatalog() {
  if (catalogOpen.value) {
    catalogOpen.value = false
    return
  }
  await openCatalog()
}

/* 供父级（笔记面板 → 左侧快捷栏的"笔记目录"按钮）打开目录。
   阅读模式有自己的目录实例：它绑的是浮层内部的滚动容器，标题 id 也带前缀，
   和笔记面板那个"锚在页面上、滚动容器是 documentElement"的目录不是一套东西。 */
async function openCatalog() {
  catalogOpen.value = true
  await nextTick()
  // MdCatalog 自己通过事件总线向预览实例要标题列表，这里只判断有没有标题，
  // 用于决定"空状态"还是目录树（与笔记面板同一套做法）。
  const previewElement = scrollRef.value?.querySelector?.('.md-editor-preview')
  catalogHasHeadings.value = Boolean(
    previewElement?.querySelector('h1, h2, h3, h4'),
  )
}

function isTypingTarget(target) {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    if (catalogOpen.value) {
      catalogOpen.value = false
      return
    }
    close()
    return
  }
  if (isTypingTarget(event.target)) return
  if (catalogOpen.value) return
  /* 带修饰键的组合一律放过：Ctrl/⌘ + 加号、Ctrl+T 这些是浏览器自己的快捷键。 */
  if (event.ctrlKey || event.metaKey || event.altKey) return
  if (event.key === 't' || event.key === 'T') {
    toggleNoteReadingToolbar()
    return
  }
  if (event.key === 'ArrowLeft' && props.noteCount > 1) {
    emit('prev-note')
    return
  }
  if (event.key === 'ArrowRight' && props.noteCount > 1) {
    emit('next-note')
    return
  }
  if (event.key === '+' || event.key === '=') {
    event.preventDefault()
    changeFont(1)
  } else if (event.key === '-' || event.key === '_') {
    event.preventDefault()
    changeFont(-1)
  }
}

function bindWindow() {
  document.body.classList.add('note-reading-open')
  window.addEventListener('keydown', onKeydown)
}

function unbindWindow() {
  document.body.classList.remove('note-reading-open')
  window.removeEventListener('keydown', onKeydown)
}

/* immediate 是必需的，不是保守写法：阅读模式的开关状态由 TaskDetailView 持有
   （这样切文档时浮层不会被打断），组件在"已经打开"的状态下被挂载是常见路径 ——
   没有 immediate 就不会绑键盘、不会点 initNoteReading、也不会锁滚动。 */
watch(() => props.open, async (open) => {
  if (open) {
    /* 先把焦点记下来，退出时还回去 —— 浮层是模态的，键盘用户不该在关闭后
       丢失位置。 */
    lastActiveElement = document.activeElement
    /* initNoteReading 是异步的，但它第一步就同步应用了 localStorage 缓存，
       所以首帧字号/对齐/行宽就是对的，网络回来的账号配置只是覆盖。 */
    initNoteReading()
    bindWindow()
    await nextTick()
    scrollRef.value?.focus?.({ preventScroll: true })
    updateProgress()
  } else {
    unbindWindow()
    catalogOpen.value = false
    progress.value = 0
    if (lastActiveElement instanceof HTMLElement) lastActiveElement.focus?.({ preventScroll: true })
    lastActiveElement = null
  }
}, { immediate: true })

/* 切换笔记时浮层保持打开，但滚动位置和目录必须回到新笔记的开头。 */
watch(() => props.content, async () => {
  if (!props.open) return
  catalogOpen.value = false
  await nextTick()
  scrollRef.value?.scrollTo?.({ top: 0 })
  updateProgress()
})

onBeforeUnmount(() => {
  // 路由离开 / 笔记被删除时组件会被直接卸载，兜底解锁页面滚动。
  if (props.open) unbindWindow()
})

/* 暴露给笔记面板：左侧快捷栏的"笔记目录"按钮最终要打开这里这个目录。 */
defineExpose({ openCatalog, toggleCatalog })
</script>

<style scoped>
/* z-index 取值理由见组件顶部注释：高于应用内一切，低于 Element Plus 弹层基线。 */
.note-reading {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  flex-direction: column;
  /* 全屏阅读必须完全不透明，否则会透出下层页面文字。五套主题各有自己的纸张色。 */
  background: var(--y2w-panel-bg-solid);
  color: var(--y2w-text);
  font-family: var(--y2w-font);
}

/* ===== 顶部进度条 ===== */
.nr-progress {
  flex: 0 0 2px;
  height: 2px;
  background: var(--y2w-bg-4);
}

.nr-progress span {
  display: block;
  height: 100%;
  background: var(--y2w-green);
  transform-origin: left center;
  transform: scaleX(0);
  transition: transform .12s linear;
}

/* ===== 工具栏 =====
   **高度必须与展开/收起无关**：标题栏是 flex 列里的一行，它一变矮就把下面的
   正文区整体往上顶，看起来就是"画面跳动"。做法不是给标题栏写死高度，而是让
   收起态唯一剩下的元素（折叠开关）和展开态的工具条**一样高**（都 24px）——
   这样两种状态的整行高度天然相等，不存在需要同步维护的魔法数字。 */
.nr-bar {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 4px 14px;
  border-bottom: 1px solid var(--y2w-glass-border);
  background: var(--y2w-surface-2);
  backdrop-filter: blur(14px);
}

.nr-head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.nr-badge {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid var(--y2w-green-border-soft);
  border-radius: 8px;
  color: var(--y2w-green);
  background: var(--y2w-green-surface-soft);
  font-size: 10px;
  letter-spacing: .3px;
}

.nr-name {
  overflow: hidden;
  color: var(--y2w-text-h);
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nr-count {
  flex: 0 0 auto;
  color: var(--y2w-text-muted);
  font: 10px var(--y2w-font-mono);
}

/* ===== 工具条 =====
   一整块分段控件。**以前是三个各自带边框的小方框，每个还顶着一个 10px 的分组
   标题（字号 / 对齐 / 行宽）**，整条 505×53，在全屏阅读里太占地方。
   现在：去掉分组标题（它们的名字移进了各自按钮的 tooltip）、合并外框、字号
   11px 但按钮只 20px 高，实测 24px 高、约 260px 宽。 */
.nr-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  /* 不换行 + 可横向滚动：换行会把标题栏撑高，破坏"收起/展开等高"这条不变量；
     窗口很窄时让工具条自己滚，而不是把整行挤成两行。 */
  flex-wrap: nowrap;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
  justify-content: flex-end;
  padding: 1px;
  border: 1px solid var(--y2w-glass-border);
  border-radius: 8px;
  background: var(--y2w-overlay-2);
  /* 靠右贴着折叠开关。没有这条的话，标题栏是 space-between 且有三个子元素
     （标题 / 工具条 / 折叠开关），工具条会被摊到**正中间** —— 看起来像居中。
     自动外边距会吃掉全部剩余空间，space-between 也就没东西可分了。 */
  margin-left: auto;
}

.nr-tools::-webkit-scrollbar { display: none; }

.nr-group {
  position: relative;
  display: inline-flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 1px;
}

/* 组与组之间的一根细竖线（工具条里直接放着的"目录/退出"也走同一套）。
   用伪元素而不是 border-left：按钮是圆角，left 边框会渲染成括号形状。 */
.nr-group + .nr-group::before,
.nr-tools > .nr-btn::before {
  content: '';
  position: absolute;
  top: 50%;
  left: -4px;
  width: 1px;
  height: 12px;
  margin-top: -6px;
  background: var(--y2w-border-soft);
}

.nr-readout {
  min-width: 24px;
  color: var(--y2w-text-muted);
  font: 10px var(--y2w-font-mono);
  text-align: center;
  white-space: nowrap;
}

.nr-btn {
  position: relative;
  /* 不缩不折行：窄屏下工具条靠横向滚动消化，按钮绝不能被压扁
     （压扁会让"A－""退出"这类文字换行，按钮从 20px 变成 30px，
     顺手把"收起/展开等高"这条不变量也破坏掉）。 */
  flex: 0 0 auto;
  white-space: nowrap;
  min-height: 20px;
  min-width: 20px;
  padding: 0 5px;
  border: 1px solid transparent;
  border-radius: 5px;
  color: var(--y2w-text);
  background: transparent;
  font: 500 11px var(--y2w-font);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}

.nr-btn:hover:not(:disabled) {
  color: var(--y2w-text-h);
  background: var(--y2w-bg-5);
}

.nr-btn:disabled {
  opacity: .4;
  cursor: not-allowed;
}

.nr-btn.is-on {
  color: var(--y2w-green);
  background: var(--y2w-green-surface-soft);
  border-color: var(--y2w-green-border-soft);
}

.nr-btn-font {
  font-family: var(--y2w-font-mono);
}

/* 目录 / 退出现在都待在工具条这块分段控件里面，不再各自画边框 ——
   外面已经有一圈了，里面再套方框是之前"太笨重"的主要来源。 */
.nr-btn-catalog {
  color: var(--y2w-text-muted);
}

.nr-btn-exit {
  color: var(--y2w-text);
}

/* ===== 工具折叠开关 =====
   收起工具条是给"沉浸阅读"用的：正文之外只剩标题和这一个按钮。
   刻意做成"带文字"的按钮而不是光秃秃的箭头 —— 收起来时它是唯一的入口，
   得让人一眼知道点它能把工具找回来。

   两个高度都是必须的：24px 与工具条外框（20 按钮 + 2 内边距 + 2 边框）等高，
   这样收起 / 展开时标题栏整行高度不变，正文不会跟着上下跳；min-width 是让
   收起态的按钮不至于比展开态的工具条窄太多而显得突兀。 */
.nr-tools-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  flex: 0 0 auto;
  min-height: 24px;
  color: var(--y2w-text-muted);
  border-color: var(--y2w-border-soft);
  background: var(--y2w-overlay-2);
}

.nr-tools-toggle:hover:not(:disabled) {
  color: var(--y2w-text-h);
  border-color: var(--y2w-border-stronger);
  background: var(--y2w-bg-5);
}

.nr-tools-toggle svg {
  width: 13px;
  height: 13px;
  flex: 0 0 auto;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* 收起态**不做任何高度/内边距变化** —— 原来这里给 padding-block 加到 6px，
   与折叠开关的等高设计冲突，正是"收起时正文往上跳"的来源之一。 */

/* ===== 正文区 ===== */
.nr-scroll {
  position: relative;   /* MdCatalog 要求滚动容器是定位元素，否则它算 offsetTop 会偏 */
  flex: 1 1 auto;
  overflow-y: auto;
  overflow-x: hidden;
  outline: none;
  overscroll-behavior: contain;
  scrollbar-width: thin;
}

.nr-doc {
  /* 字号只在这里设一次：正文、标题（em 相对值）、行宽（em）全都跟着走。
     行宽用 em 而不是 px，字号调大时一行的字数基本保持不变。 */
  font-size: var(--nr-fs);
  line-height: 1.85;
  margin-inline: auto;
  padding: 34px 26px 96px;
}

.note-reading.is-width-wide .nr-doc { max-width: none; }
.note-reading.is-width-medium .nr-doc { max-width: 46em; }
.note-reading.is-width-narrow .nr-doc { max-width: 32em; }

/* 段落级对齐。**不能**写成 `.md-editor-preview { text-align: … }` ——
   text-align 会继承，代码块、表格单元格、mermaid 里的文本都会跟着变，
   代码块尤其难看。这里只点名块级文本元素，代码/表格/图表完全不受影响。 */
.note-reading.is-align-center :deep(.md-editor-preview :is(p, h1, h2, h3, h4, h5, h6, blockquote, li, figcaption)) {
  text-align: center;
}

.note-reading.is-align-right :deep(.md-editor-preview :is(p, h1, h2, h3, h4, h5, h6, blockquote, li, figcaption)) {
  text-align: right;
}

/* ===== 底部翻页 ===== */
.nr-pager {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  padding: 7px 16px;
  border-top: 1px solid var(--y2w-glass-border);
  background: var(--y2w-surface-2);
  backdrop-filter: blur(14px);
}

.nr-pager-pos {
  min-width: 56px;
  color: var(--y2w-text-muted);
  font: 11px var(--y2w-font-mono);
  text-align: center;
}

.nr-btn-pager {
  border-color: var(--y2w-border-soft);
  background: var(--y2w-bg-3);
}

/* ===== 目录抽屉 ===== */
.nr-cat-backdrop {
  position: absolute;
  inset: 0;
  z-index: 1;
  padding: 0;
  border: 0;
  background: var(--y2w-overlay-4);
  cursor: default;
}

.nr-cat {
  position: absolute;
  z-index: 2;
  top: 0;
  bottom: 0;
  left: 0;
  width: min(300px, 86vw);
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--y2w-green-border-soft);
  background: var(--y2w-surface-9);
  box-shadow: 12px 0 34px var(--y2w-shadow-heavy);
}

/* 有左侧快捷栏时把抽屉右移，别被那条栏压住左边缘。
   56px = 栏展开时的 left 8px + 宽 38px + 10px 间距，和笔记面板目录面板
   用 left: 54px 避开同一条栏是同一个意思。只在桌面端做 —— 移动端的快捷栏
   在右下角，抽屉贴左边反而更好用。 */
@media (min-width: 901px) {
  .note-reading.has-rail .nr-cat {
    left: 56px;
  }
}

.nr-cat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 13px;
  border-bottom: 1px solid var(--y2w-border-soft);
}

.nr-cat-head > div {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.nr-cat-head strong {
  color: var(--y2w-text-h);
  font-size: 13px;
}

.nr-cat-head span {
  margin-top: 2px;
  color: var(--y2w-text-muted);
  font-size: 10px;
}

.nr-cat-head button {
  width: 27px;
  height: 27px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  padding: 0;
  border: 1px solid var(--y2w-border-soft);
  border-radius: 7px;
  color: var(--y2w-text-muted);
  background: var(--y2w-bg-2);
  cursor: pointer;
}

.nr-cat-head button:hover {
  color: var(--y2w-green);
  border-color: var(--y2w-green-border);
}

.nr-cat-head svg {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

.nr-cat-body {
  flex: 1 1 auto;
  overflow-y: auto;
  padding: 9px 8px 12px;
  scrollbar-width: thin;
}

.nr-cat-body :deep(.md-editor-catalog) {
  --md-color: var(--y2w-text-soft);
  --md-bk-color: transparent;
  font: 400 12px var(--y2w-font);
}

.nr-cat-body :deep(.md-editor-catalog-indicator) {
  width: 3px;
  background: var(--y2w-green);
}

.nr-cat-body :deep(.md-editor-catalog-active > span),
.nr-cat-body :deep(.md-editor-catalog-link span:hover) {
  color: var(--y2w-green-light);
}

.nr-cat-empty {
  min-height: 140px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.nr-cat-empty small {
  color: var(--y2w-text-muted-2);
  font-size: 10px;
}

/* ===== 接管 md-editor-v3 的预览排版层 =====
   与 TaskNotePanel.vue 里同名的那一块**必须保持一致**：md-editor-v3 通过
   `@import '@vavt/markdown-theme/css/all.css'` 带进来约 30 个 --md-theme-* 变量，
   值全按白底页面挑的硬编码色，不覆盖的话浅色标题、近黑表格斑马纹会跟着跑。
   那边有更详细的成因说明。

   为什么必须写在组件 scoped 里、不能提到全局样式表：all.css 的选择器是
   `.md-editor .md-editor-preview`（0,2,0），全局写成同一个特异性只能靠加载顺序
   决胜，而顺序取决于 chunk 拆分，不可靠。scoped 之后选择器带 [data-v-*]，
   实际特异性 (0,3,0)，稳定压过库；同时值全部写成 var(--y2w-*)，五套主题自动跟随。

   注意编辑器侧不能写 `.note-md-editor .md-editor …`（两者是同一个元素），
   这里没有那个问题：.md-editor 是 .nr-doc 的后代。 */
.note-reading :deep(.md-editor),
.note-reading :deep(.md-editor-preview-wrapper),
.note-reading :deep(.md-editor-preview) {
  background: transparent !important;
}

.note-reading :deep(.md-editor-preview) {
  /* 字号由 .nr-doc 给的继承值决定（库无条件写死 16px，这里必须显式 inherit）。
     padding 归零：留白交给 .nr-doc，阅读模式需要比面板更宽的呼吸空间。 */
  font-size: inherit;
  padding: 0;
  color: var(--y2w-text) !important;

  --md-theme-color: var(--y2w-text);
  --md-theme-color-reverse: var(--y2w-bg-inverse);
  --md-theme-color-hover: var(--y2w-bg-hover);
  --md-theme-color-hover-inset: var(--y2w-bg-5);

  --md-theme-heading-color: var(--y2w-text-h);
  --md-theme-heading-border: none;

  --md-theme-link-color: var(--y2w-green);
  --md-theme-link-hover-color: var(--y2w-green-bright);

  --md-theme-border-color: var(--y2w-border);
  --md-theme-border-color-inset: var(--y2w-border-light);
  --md-theme-border-color-reverse: var(--y2w-border-strong);

  --md-theme-bg-color: var(--y2w-bg-card);
  --md-theme-bg-color-inset: var(--y2w-bg-elevated);

  --md-theme-quote-color: var(--y2w-text-dim);
  --md-theme-quote-border: 4px solid var(--y2w-green-border);
  --md-theme-quote-bg-color: var(--y2w-quote-bg);

  --md-theme-table-stripe-color: var(--y2w-table-stripe);
  --md-theme-table-tr-bg-color: transparent;
  --md-theme-table-td-border-color: var(--y2w-border);

  --md-theme-code-block-bg-color: var(--y2w-code-bg);
  --md-theme-code-block-color: var(--y2w-text);
  --md-theme-code-inline-color: var(--y2w-green);
  --md-theme-code-inline-bg-color: var(--y2w-green-surface-soft);
  --md-theme-code-active-color: var(--y2w-green-bright);
  --md-theme-code-copy-tips-color: var(--y2w-text);
  --md-theme-code-copy-tips-bg-color: var(--y2w-panel-bg);

  --md-theme-radius-s: var(--y2w-r-sm);
  --md-theme-radius-m: var(--y2w-r-md);
}

/* 行高。库把正文写死 1.6、引用 2em，而且写在 `div.default-theme p` 这类选择器上
   （特异性 (0,2,1)）—— 继承值赢不了直接规则，必须点名覆盖。
   长文阅读 1.85 比 1.6 明显省力，这是阅读模式最直接的体感差别。 */
.note-reading :deep(.md-editor-preview :is(p, li, blockquote, td)) {
  line-height: 1.85;
}

/* 行内代码的底框高度也得跟着字号走：库给它写死 line-height:22px，
   字号调到 24px 时行内代码会被压成扁平一条。 */
.note-reading :deep(.md-editor-preview code) {
  line-height: 1.45;
}

/* 代码块跟随阅读字号缩放，并恢复紧凑行距。
   库把它们写死 14px / line-height:1.6，不覆盖的话正文调到 24px 时代码块
   会显得又小又挤。这里的选择器特异性高于上一条，所以要把行距写回来。

   **字号必须用 calc(var(--nr-fs) * …) 而不是 em**：`em` 相对的是父元素
   `.md-editor-code` 的字号，而库把那一层写死成 12px（代码块顶栏用的），
   于是 .85em 会算成 10.2px —— 无论正文调到多大都不变。实测过，别改回去。 */
.note-reading :deep(.md-editor-preview .md-editor-code pre code) {
  font-size: calc(var(--nr-fs) * .85);
  line-height: 1.6;
}

/* 语法高亮的底色来自 hljs 的样式表（运行时从 CDN 注入，令牌覆盖不到），
   这里只压掉它的 background，底色统一交给 --y2w-code-bg。 */
.note-reading :deep(.md-editor-preview .hljs) {
  background: transparent !important;
}

.note-reading :deep(.md-editor-preview .mermaid) {
  max-width: 100%;
  overflow-x: auto;
}

.note-reading :deep(.md-editor-preview .mermaid svg) {
  max-width: 100%;
  height: auto;
}

/* ===== 移动端 =====
   单行：标题 + 工具条 + 折叠开关。工具条横向可滚（按钮不够放时滑动查看）。
   原来是两行布局 67px 高，而且收起时会少掉一行、正文跟着上跳 —— 单行后
   与桌面端同一套"展开/收起等高"的不变量，既更矮也不会跳。 */
@media (max-width: 860px) {
  .nr-bar {
    gap: 6px;
    padding: 4px 10px;
  }

  /* 徽标在手机上只是重复信息，位置让给标题 */
  .nr-badge { display: none; }

  .nr-head {
    flex: 1 1 auto;
    min-width: 64px;
    order: 1;
  }

  .nr-tools {
    order: 2;
    flex: 0 1 auto;
    justify-content: flex-start;
  }

  .nr-tools-toggle { order: 3; }

  .nr-btn {
    min-height: 20px;
    padding: 0 4px;
    font-size: 11px;
  }

  /* 必须写在上面那条 .nr-btn 之后：两者特异性相同，靠顺序生效。
     漏了这条，移动端折叠开关会被压成 20px，收起时标题栏矮 3px —— 又开始跳。 */
  .nr-tools-toggle { min-height: 24px; }

  .nr-doc {
    padding: 20px 16px 72px;
  }

  .note-reading.is-width-medium .nr-doc,
  .note-reading.is-width-narrow .nr-doc {
    /* 窄屏下再限宽只会白扔屏幕，交给 padding 控制 */
    max-width: none;
  }
}
</style>
