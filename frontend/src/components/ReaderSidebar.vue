<template>
  <div
    class="reader-sidebar-host"
    :class="{
      'is-collapsed': collapsed,
      'is-mobile-open': mobileOpen,
      'is-left': railSide === 'left',
      'is-right': railSide === 'right',
      'is-side-switching': sideSwitching,
    }"
  >
    <nav
      class="reader-quick-rail"
      :class="{
        'is-expanded': quickVisible,
        'is-pinned': quickExpanded,
        'is-preview': quickHoverPreview && !quickExpanded,
        'is-right': railSide === 'right',
      }"
      aria-label="阅读快捷操作"
      @pointerenter="showQuickPreview"
      @pointerleave="hideQuickPreview"
    >
      <button
        class="reader-quick-toggle"
        type="button"
        :title="quickExpanded ? '收起快捷栏' : '固定展开快捷栏'"
        :aria-label="quickExpanded ? '收起快捷栏' : '固定展开快捷栏'"
        :aria-expanded="quickVisible"
        @click="toggleQuickExpanded"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="quickExpanded ? 'm15 18-6-6 6-6' : 'm9 18 6-6-6-6'"/></svg>
      </button>
      <template v-if="quickVisible">
        <span v-if="hasLibrary || catalogEntryVisible" class="reader-quick-divider"></span>
        <!-- 文档集专属：没有文档集时这两个入口没有内容可指，直接不渲染，
             而不是留一颗点了弹空的按钮。"非文档集进来时缩减"就是靠这一条
             加上下面那条目录条件自然实现的。 -->
        <button
          v-if="hasLibrary"
          type="button"
          title="文档目录"
          aria-label="文档目录"
          @click="openPanel('documents')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h10M4 18h16"/></svg>
        </button>
        <!-- 笔记目录：只有"有笔记"且当前不是在读纯文本时才成立。
             优化文本和原始转写没有标题可锚（目录靠 Markdown 的 # 抽取），
             对它们留一颗目录按钮只会点出一个空面板。 -->
        <button
          v-if="catalogEntryVisible"
          type="button"
          title="笔记目录"
          aria-label="笔记目录"
          @click="openPanel('note')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14M5 12h14M5 19h14"/><circle cx="3" cy="5" r=".7" fill="currentColor" stroke="none"/><circle cx="3" cy="12" r=".7" fill="currentColor" stroke="none"/><circle cx="3" cy="19" r=".7" fill="currentColor" stroke="none"/></svg>
        </button>
        <!-- 阅读模式开关：笔记 / 优化文本 / 原始转写都能进，所以按"三种里
             至少有一种可读"来判断，而不是只看笔记。 -->
        <button
          type="button"
          :title="readingOpen ? '退出阅读模式' : '进入阅读模式'"
          :aria-label="readingOpen ? '退出阅读模式' : '进入阅读模式'"
          :aria-pressed="readingOpen"
          :disabled="!readable"
          @click="emit('toggle-reading')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14"/></svg>
        </button>
        <template v-if="hasLibrary">
          <span class="reader-quick-divider"></span>
          <button type="button" title="上一篇" aria-label="上一篇" :disabled="!previousItem || loading" @click="selectItem(previousItem)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m18 15-6-6-6 6"/></svg>
          </button>
          <button type="button" title="下一篇" aria-label="下一篇" :disabled="!nextItem || loading" @click="selectItem(nextItem)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>
          </button>
        </template>
        <button v-if="assistant" type="button" class="ask-reader" :class="{ 'is-busy': assistant.streaming }"
          title="站内助手" aria-label="打开站内助手" :aria-expanded="assistant.open" @click="askAssistant">
          <AssistantMark />
        </button>
        <!-- 把整条栏挪到另一侧。桌面端与移动端都支持：
             桌面端还连带把展开的面板换列，移动端连带把抽屉的滑出方向翻转。 -->
        <span class="reader-quick-divider"></span>
        <button
          type="button"
          :title="railSide === 'right' ? '快捷栏移到左侧' : '快捷栏移到右侧'"
          :aria-label="railSide === 'right' ? '快捷栏移到左侧' : '快捷栏移到右侧'"
          @click="toggleRailSide"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6 4 12l5 6"/><path d="m15 6 5 6-5 6"/></svg>
        </button>
      </template>
    </nav>

    <button v-if="mobileOpen" class="reader-mobile-backdrop" type="button" aria-label="关闭目录" @click="mobileOpen = false"></button>

    <aside class="reader-sidebar" :aria-label="panel === 'note' ? '笔记目录' : '文档集目录'">
        <header class="reader-sidebar-header">
          <div class="reader-library-heading">
            <button
              v-if="panel === 'documents' && hasLibrary"
              type="button"
              class="reader-back-btn"
              title="返回文档集"
              @click="$emit('back')"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
            </button>
            <div>
              <strong>{{ headingTitle }}</strong>
              <span :title="headingMeta">{{ headingMeta }}</span>
            </div>
          </div>
          <button v-if="assistant" type="button" class="ask-reader" :class="{ 'is-busy': assistant.streaming }"
            title="站内助手" aria-label="打开站内助手" :aria-expanded="assistant.open" @click="askAssistant">
            <AssistantMark />
          </button>
          <button class="reader-collapse-btn reader-desktop-only" type="button" title="收起目录" @click="setCollapsed(true)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
          </button>
          <button class="reader-collapse-btn reader-mobile-only" type="button" title="关闭目录" @click="mobileOpen = false">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
          </button>
        </header>

        <!-- 两个面板都常驻 DOM（v-show 而非 v-if）：
             笔记目录的内容由 TaskNotePanel 通过 Teleport 注入下面那个空节点，
             容器一旦被移除，Teleport 的目标就变成游离节点，目录会丢。 -->
        <div v-show="panel === 'documents'" class="reader-panel">
          <label class="reader-search">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
            <input v-model="keyword" type="search" placeholder="搜索标题或简介" autocomplete="off" />
            <button v-if="keyword" type="button" aria-label="清空搜索" @click="keyword = ''">×</button>
          </label>

          <div ref="listRef" class="reader-item-list">
            <button
              v-for="entry in filteredItems"
              :key="entry.item_id"
              :ref="element => setItemRef(element, entry.item_id)"
              type="button"
              class="reader-item"
              :class="{ active: entry.item_id === currentItemId }"
              :disabled="loading"
              @click="selectItem(entry)"
            >
              <span class="reader-item-number">{{ sequenceById.get(entry.item_id) }}</span>
              <span class="reader-item-copy">
                <strong :title="entry.title">{{ entry.title }}</strong>
                <small v-if="entry.description" :title="entry.description">{{ entry.description }}</small>
              </span>
              <span v-if="entry.item_id === currentItemId" class="reader-current-dot" aria-label="当前文档"></span>
            </button>
            <div v-if="!filteredItems.length" class="reader-empty">
              {{ hasLibrary ? '未找到匹配文档' : '当前任务不在文档集中' }}
            </div>
          </div>

          <footer class="reader-navigation">
            <button type="button" :disabled="!previousItem || loading" @click="selectItem(previousItem)">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
              上一篇
            </button>
            <button type="button" :disabled="!nextItem || loading" @click="selectItem(nextItem)">
              下一篇
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg>
            </button>
          </footer>
        </div>

        <div v-show="panel === 'note'" class="reader-panel">
          <!-- TaskNotePanel 的 MdCatalog 通过 Teleport 落在这里，外观与文档目录完全一致 -->
          <div ref="noteSlotEl" class="reader-note-slot"></div>
        </div>
    </aside>
  </div>
</template>

<script setup>
import { computed, inject, nextTick, onMounted, ref, watch } from 'vue'
import { applyNoteReading, noteReadingState, setNoteReading } from '../utils/noteReading.js'

import AssistantMark from './AssistantMark.vue'
const assistant = inject('siteAssistant', null)
function askAssistant() {
  mobileOpen.value = false
  assistant.value?.openPanel()
}

const props = defineProps({
  library: { type: Object, default: null },
  items: { type: Array, default: () => [] },
  currentItemId: { type: [String, Number], default: null },
  previousItem: { type: Object, default: null },
  nextItem: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  /* 是否已有笔记：决定"笔记目录"入口能不能出现 */
  hasNote: { type: Boolean, default: false },
  /* 三种内容（笔记 / 优化文本 / 原始转写）里至少有一种可读：
     快捷栏那颗"阅读模式"按钮据此决定是否置灰 */
  readable: { type: Boolean, default: false },
  /* 当前是否正在阅读浮层里读纯文本（优化文本 / 原始转写）。
     这两种内容没有标题可锚，目录入口要整块消失 —— 不是置灰，
     置灰等于留一颗必然点空的按钮。 */
  textReading: { type: Boolean, default: false },
  /* 当前笔记标题，用作笔记目录面板头部的副标题 */
  noteTitle: { type: String, default: '' },
  /* 全屏阅读模式是否开着：快捷栏那颗按钮据此切换"进入/退出"的语义 */
  readingOpen: { type: Boolean, default: false },
})

const emit = defineEmits(['navigate', 'back', 'panel-change', 'panel-sync', 'toggle-reading'])

const keyword = ref('')
const mobileOpen = ref(false)
const collapsed = ref(true)
const quickExpanded = ref(true)
const quickHoverPreview = ref(false)
const listRef = ref(null)
const noteSlotEl = ref(null)
const itemRefs = new Map()

/* 侧栏同一时刻只展示一个面板：文档目录 / 笔记目录互斥。
   之前笔记目录是独立的浮动面板，两边各开各的，才会出现"同时打开、互相打架"。 */
const panel = ref('documents')

const hasLibrary = computed(() => Boolean(props.library))
/* 目录入口是否存在：读纯文本时整块不渲染（见 textReading 的 props 注释） */
const catalogEntryVisible = computed(() => props.hasNote && !props.textReading)
const sequenceById = computed(() => new Map(props.items.map((item, index) => [item.item_id, index + 1])))
const currentNumber = computed(() => sequenceById.value.get(props.currentItemId) || 0)

const headingTitle = computed(() => (panel.value === 'note' ? '笔记目录' : (props.library?.title || '文档目录')))
const headingMeta = computed(() => {
  if (panel.value === 'note') return props.noteTitle || '点击标题快速定位'
  return `${currentNumber.value} / ${props.items.length}`
})

const filteredItems = computed(() => {
  const query = keyword.value.trim().toLocaleLowerCase()
  if (!query) return props.items
  return props.items.filter(item => `${item.title || ''}\n${item.description || ''}`.toLocaleLowerCase().includes(query))
})
const quickVisible = computed(() => quickExpanded.value || quickHoverPreview.value)

/* 快捷栏停在视图的哪一侧。只有 left / right 两档，桌面端与移动端都生效。
   鼠标常年停在右侧时，把栏挪过去能少一半横穿屏幕的操作。 */
const railSide = computed(() => noteReadingState.railSide)

/* 换边的那一两帧要关掉过渡。
   原因：移动端抽屉靠 transform 停在屏外（左侧 translateX(-105%)、右侧 +105%），
   而这个属性带 .25s 过渡。切边时符号翻转，那个 86vw 宽的抽屉会**横穿整个屏幕**
   滑到另一侧 —— 看起来像"整页都在挪"。关掉过渡后它直接出现在目标侧的屏外位置，
   真正的滑入/滑出动画（is-mobile-open 触发的）不受影响。 */
const sideSwitching = ref(false)

function toggleRailSide() {
  sideSwitching.value = true
  setNoteReading({ railSide: railSide.value === 'left' ? 'right' : 'left' })
  /* 等这一帧把新位置画上去，再恢复过渡 */
  nextTick(() => {
    requestAnimationFrame(() => { sideSwitching.value = false })
  })
}

function showQuickPreview(event) {
  if (
    !quickExpanded.value
    && event.pointerType !== 'touch'
    && window.matchMedia('(min-width: 901px)').matches
  ) {
    quickHoverPreview.value = true
  }
}

function hideQuickPreview() {
  quickHoverPreview.value = false
}

function toggleQuickExpanded() {
  quickExpanded.value = !quickExpanded.value
  quickHoverPreview.value = false
}

function setCollapsed(value) {
  collapsed.value = value
  if (value) {
    quickExpanded.value = true
    quickHoverPreview.value = false
  }
}

/**
 * 打开指定面板。再次点击同一个面板 = 收起（与"文档目录"原来的行为一致）。
 * 移动端没有常驻侧栏，点任何入口都只负责把抽屉拉开。
 */
function openPanel(next) {
  if (next === 'documents' && !hasLibrary.value) return
  if (next === 'note' && !props.hasNote) return

  if (next !== panel.value) {
    panel.value = next
    collapseDocSearch()
  }

  if (window.matchMedia('(max-width: 900px)').matches) {
    mobileOpen.value = true
  } else if (!collapsed.value && panel.value === next) {
    setCollapsed(true)
    return
  } else {
    setCollapsed(false)
  }
  emit('panel-change', next)
}

/* 供父级外部驱动（例如切走笔记页时把侧栏切回文档目录） */
function showPanel(next) {
  if (next === 'documents' && !hasLibrary.value) {
    setCollapsed(true)
    return
  }
  if (next === panel.value) return
  panel.value = next
  collapseDocSearch()
  emit('panel-change', next)
}

function collapseDocSearch() {
  keyword.value = ''
}

function setItemRef(element, itemId) {
  if (element) itemRefs.set(itemId, element)
  else itemRefs.delete(itemId)
}

function selectItem(item) {
  if (!item || props.loading) return
  mobileOpen.value = false
  if (item.item_id === props.currentItemId) return
  emit('navigate', item)
}

async function revealCurrentItem() {
  await nextTick()
  itemRefs.get(props.currentItemId)?.scrollIntoView({ block: 'nearest' })
}

watch(() => props.currentItemId, revealCurrentItem)
watch(filteredItems, revealCurrentItem)

/* 没有文档集（直接打开任务详情）时，文档目录没有内容可列，
   默认停在笔记目录；有文档集时回到文档目录。

   **这里只能发 panel-sync，不能发 panel-change**：panel-change 是"用户点了目录入口"，
   父级收到 'note' 会把当前标签切到笔记。这两个 watcher 是组件自己决定的默认值／兜底，
   在直接打开任务详情（没有文档集）时会立即触发 —— 用 panel-change 就会把"笔记"标签
   强行选中，哪怕这篇任务根本没有笔记。 */
watch(hasLibrary, (value) => {
  if (!value && panel.value === 'documents') {
    panel.value = 'note'
    emit('panel-sync', panel.value)
  }
}, { immediate: true })

/* 笔记被删光时不能把面板停在一个空目录上（同样只是兜底，用 panel-sync） */
watch(() => props.hasNote, (value) => {
  if (!value && panel.value === 'note') {
    if (hasLibrary.value) panel.value = 'documents'
    else setCollapsed(true)
    emit('panel-sync', panel.value)
  }
})

/* 开始在阅读浮层里读纯文本时，目录入口整块消失；面板要是还停在笔记目录上，
   就成了一块没有入口的孤儿面板（只能靠浮层盖住），所以顺手收掉：
   有文档集时退回文档目录（阅读模式下它会浮到浮层之上），没有就收起。 */
watch(() => props.textReading, (value) => {
  if (!value || panel.value !== 'note') return
  if (hasLibrary.value) {
    panel.value = 'documents'
    emit('panel-sync', panel.value)
  } else {
    setCollapsed(true)
  }
})

/* 同步读一次缓存（localStorage，不发请求），让快捷栏的首帧就在上次那一侧 ——
   放进 onMounted 会先按 default 渲染一帧再跳过去，肉眼可见地闪一下。
   账号配置的权威值由 initNoteReading 在进阅读模式时再对齐。 */
applyNoteReading()

onMounted(revealCurrentItem)

defineExpose({ noteSlotEl, openPanel, showPanel, panel })
</script>

<style scoped>
.reader-sidebar-host { width: 292px; flex: 0 0 292px; min-width: 0; margin-right: 18px; align-self: stretch; transition: width .25s ease, flex-basis .25s ease, margin-right .25s ease; }
.reader-sidebar-host.is-collapsed { width: 0; flex-basis: 0; margin-right: 0; }
.reader-sidebar { position: sticky; top: 62px; align-self: flex-start; height: calc(100vh - 78px); display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--y2w-border-soft); border-radius: 14px; background: var(--y2w-surface-6); box-shadow: 0 12px 35px var(--y2w-shadow-color), inset 0 1px 0 var(--y2w-bg-3); backdrop-filter: blur(18px); transition: opacity .2s ease, background .2s ease, box-shadow .2s ease; }
.reader-sidebar button, .reader-sidebar input { font-family: var(--y2w-font); }
.reader-sidebar svg, .reader-quick-rail svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
@media (min-width:901px) {
  .reader-sidebar-host.is-collapsed .reader-sidebar { position:absolute; height:0; width:0; overflow:hidden; }
  .reader-sidebar-host:not(.is-collapsed) .reader-sidebar { top:84px; height:calc(100dvh - 102px); background:var(--paper-surface); box-shadow:none }
}
.is-collapsed .reader-sidebar { visibility: hidden; pointer-events: none; opacity: 0; }
.reader-quick-rail { position: fixed; z-index: 60; top: 50%; left: 0; width: 38px; display: none; flex-direction: column; align-items: center; gap: 3px; padding: 5px 3px; border: 1px solid var(--y2w-border-soft); border-left: 0; border-radius: 0 11px 11px 0; background: var(--y2w-surface-1); box-shadow: 0 8px 22px var(--y2w-inset-lo), inset 0 1px 0 var(--y2w-bg-3); opacity: .46; backdrop-filter: blur(12px); transform: translateY(-50%); transition: left .2s ease, width .2s ease, opacity .2s ease, background .2s ease, box-shadow .2s ease; }
.is-collapsed .reader-quick-rail { display: flex; }
.reader-quick-rail.is-expanded { left: 8px; border-left: 1px solid var(--y2w-border-soft); border-radius: 11px; background: var(--y2w-surface-2); opacity: .62; }
.reader-quick-rail.is-expanded.is-preview { left: 0; border-left: 0; border-radius: 0 11px 11px 0; }
.reader-quick-rail:hover, .reader-quick-rail:focus-within { border-color: var(--y2w-green-border-soft); background: var(--y2w-surface-5); box-shadow: 0 10px 28px var(--y2w-shadow-strong); opacity: .96; }
.reader-quick-rail:not(.is-expanded) { width: 25px; padding-right: 0; padding-left: 0; }
.reader-quick-rail:not(.is-expanded):focus-within { background: var(--y2w-surface-2); box-shadow: 0 8px 22px var(--y2w-shadow-color); opacity: .62; }
.reader-quick-rail button { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; flex: 0 0 auto; padding: 0; border: 0; border-radius: 8px; color: var(--y2w-text-muted); background: transparent; cursor: pointer; transition: color .18s ease, background .18s ease; }
.reader-quick-rail:not(.is-expanded) button { width: 24px; border-radius: 0 7px 7px 0; }
.reader-quick-rail button:hover:not(:disabled) { color: var(--y2w-green-light); background: var(--y2w-green-surface); }
.reader-quick-rail button:focus-visible { outline: 1px solid var(--y2w-green-border-max); outline-offset: -1px; }
.reader-quick-rail button:disabled { opacity: .28; cursor: not-allowed; }
.reader-quick-divider { width: 18px; height: 1px; margin: 2px 0; background: var(--y2w-bg-6); }
.reader-sidebar-header { display: flex; align-items: center; gap: 8px; padding: 12px; border-bottom: 1px solid var(--y2w-glass-border); }
.reader-library-heading { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0; }
.reader-library-heading > div { display: flex; flex-direction: column; min-width: 0; }
.reader-library-heading strong { overflow: hidden; color: var(--y2w-text-h); font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.reader-library-heading span { margin-top: 2px; overflow: hidden; color: var(--y2w-text-muted); font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.reader-back-btn, .reader-collapse-btn { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; flex: 0 0 auto; border: 1px solid var(--y2w-border-soft); border-radius: 7px; color: var(--y2w-text-muted); background: var(--y2w-bg-2); cursor: pointer; }
.reader-back-btn:hover, .reader-collapse-btn:hover { color: var(--y2w-green); border-color: var(--y2w-green-border); }
.reader-panel { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.reader-note-slot { flex: 1; min-height: 0; overflow-y: auto; padding: 8px 8px 12px; scrollbar-width: thin; scrollbar-color: var(--y2w-bg-9) transparent; }
.reader-note-slot::-webkit-scrollbar { width: 6px; }
.reader-note-slot::-webkit-scrollbar-track { background: transparent; }
.reader-note-slot::-webkit-scrollbar-thumb { border: 1px solid transparent; border-radius: 6px; background: var(--y2w-bg-9); background-clip: padding-box; }
.reader-note-slot::-webkit-scrollbar-thumb:hover { background: var(--y2w-green-surface-active); background-clip: padding-box; }
.reader-search { display: flex; align-items: center; gap: 7px; margin: 10px; padding: 0 10px; height: 34px; border: 1px solid var(--y2w-border-soft); border-radius: 8px; color: var(--y2w-text-muted); background: var(--y2w-overlay-1); }
.reader-search input { width: 100%; min-width: 0; border: 0; outline: 0; color: var(--y2w-text); background: transparent; font-size: 12px; }
.reader-search input::placeholder { color: var(--y2w-text-muted-2); }
.reader-search button { border: 0; color: var(--y2w-text-muted); background: transparent; cursor: pointer; font-size: 17px; }
.reader-item-list { flex: 1; min-height: 0; overflow-y: auto; padding: 0 8px 8px; scrollbar-width: thin; scrollbar-color: var(--y2w-bg-9) transparent; }
.reader-item-list::-webkit-scrollbar { width: 6px; }
.reader-item-list::-webkit-scrollbar-track { background: transparent; }
.reader-item-list::-webkit-scrollbar-thumb { border: 1px solid transparent; border-radius: 6px; background: var(--y2w-bg-9); background-clip: padding-box; }
.reader-item-list::-webkit-scrollbar-thumb:hover { background: var(--y2w-green-surface-active); background-clip: padding-box; }
.reader-item { display: flex; align-items: center; gap: 8px; width: 100%; padding: 9px 8px; border: 1px solid transparent; border-radius: 8px; text-align: left; color: var(--y2w-text); background: transparent; cursor: pointer; transition: background .18s ease, border-color .18s ease; }
.reader-item:hover { background: var(--y2w-bg-4); }
.reader-item.active { border-color: var(--y2w-green-border-soft); background: var(--y2w-green-glow); }
.reader-item:disabled { cursor: wait; }
.reader-item-number { width: 25px; flex: 0 0 25px; color: var(--y2w-text-muted-2); font: 10px var(--y2w-font-mono); text-align: right; }
.reader-item-copy { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.reader-item-copy strong, .reader-item-copy small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.reader-item-copy strong { color: inherit; font-size: 12px; font-weight: 500; }
.reader-item-copy small { margin-top: 3px; color: var(--y2w-text-muted-2); font-size: 10px; }
.reader-item.active .reader-item-copy strong { color: var(--y2w-green-light); }
.reader-current-dot { width: 6px; height: 6px; flex: 0 0 6px; border-radius: 50%; background: var(--y2w-green); box-shadow: 0 0 8px var(--y2w-green-ring-max); }
.reader-empty { padding: 28px 10px; color: var(--y2w-text-muted); font-size: 12px; text-align: center; }
.reader-navigation { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; padding: 10px; border-top: 1px solid var(--y2w-glass-border); }
.reader-navigation button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; height: 32px; border: 1px solid var(--y2w-border-strong); border-radius: 8px; color: var(--y2w-text); background: var(--y2w-bg-3); cursor: pointer; font-size: 11px; }
.reader-navigation button:hover:not(:disabled) { color: var(--y2w-green-light); border-color: var(--y2w-green-border); background: var(--y2w-green-glow); }
.reader-navigation button:disabled { opacity: .35; cursor: not-allowed; }
.reader-mobile-backdrop, .reader-mobile-only { display: none; }

/* ===== 面板挪到右侧 =====
   快捷栏在右边时，展开出来的目录也要在右边，否则点右侧的按钮、面板却从左边
   长出来，视觉上是断的。用 order 换列而不是改 DOM 顺序 —— DOM 顺序要稳定
   （笔记面板的 Teleport 目标、以及键盘 Tab 顺序都挂在它上面）。
   间距跟着镜像：左边那套是 margin-right，右边这套换成 margin-left。 */
@media (min-width: 901px) {
  .reader-sidebar-host.is-right {
    order: 2;
  }
  .reader-sidebar-host.is-right:not(.is-collapsed) {
    margin-right: 0;
    margin-left: 18px;
  }
  /* 头部"收起目录"的箭头跟着换向：面板在左边时指向左（朝左缘收起），
     挪到右边后要指向右，否则看起来像是在说"收起会跑到左边去"。
     只翻转桌面端那一颗；移动端那颗是 ×，镜像与否没差别，但不必动它。 */
  .reader-sidebar-host.is-right .reader-collapse-btn.reader-desktop-only svg {
    transform: scaleX(-1);
  }
}

/* ===== 快捷栏挪到右侧 =====
   镜像左边那一整套定位与圆角：贴着屏幕右缘时圆角在左、边框在左。
   只在桌面端生效 —— 移动端的快捷栏是右下角的横向药丸，
   位置由下面那条媒体查询写死，与左右档位无关。 */
@media (min-width: 901px) {
  .reader-quick-rail.is-right {
    right: 0;
    left: auto;
    border-left: 1px solid var(--y2w-border-soft);
    border-right: 0;
    border-radius: 11px 0 0 11px;
  }
  .reader-quick-rail.is-right.is-expanded {
    right: 8px;
    left: auto;
  }
  .reader-quick-rail.is-right.is-expanded.is-preview {
    right: 0;
    border-right: 0;
    border-left: 1px solid var(--y2w-border-soft);
    border-radius: 11px 0 0 11px;
  }
  .reader-quick-rail.is-right:not(.is-expanded) button {
    border-radius: 7px 0 0 7px;
  }
  /* 折叠箭头的方向跟着镜像：在右侧时"展开"要往左指 */
  .reader-quick-rail.is-right .reader-quick-toggle svg {
    transform: scaleX(-1);
  }
}

@media (max-width: 900px) {
  .reader-sidebar-host, .reader-sidebar-host.is-collapsed { width: 0; flex-basis: 0; margin-right: 0; }
  .reader-quick-rail, .is-collapsed .reader-quick-rail { top: auto; right: 12px; bottom: 18px; left: auto; width: 38px; min-height: 38px; display: flex; flex-direction: row; justify-content: center; padding: 3px; border: 1px solid var(--y2w-border-soft); border-radius: 20px; background: var(--y2w-surface-3); opacity: .68; transform: none; transition: width .2s ease, opacity .2s ease, background .2s ease, box-shadow .2s ease; }
  .reader-quick-rail.is-expanded { right: 12px; left: auto; width: auto; border-radius: 20px; background: var(--y2w-surface-4); opacity: .78; }
  .reader-quick-rail:not(.is-expanded) { width: 44px; min-height: 34px; padding: 2px 4px; border-radius: 10px; }
  .reader-quick-rail:not(.is-expanded) button { width: 34px; height: 28px; border-radius: 8px; }
  .reader-quick-divider { width: 1px; height: 18px; margin: 0 2px; }
  .reader-quick-toggle svg { transform: rotate(180deg); }
  .is-mobile-open .reader-quick-rail { display: none; }
  .reader-mobile-backdrop { position: fixed; inset: 0; z-index: 79; display: block; border: 0; background: var(--y2w-overlay-6); }
  .reader-sidebar, .reader-sidebar-host.is-collapsed .reader-sidebar { position: fixed; z-index: 80; top: 0; bottom: 0; left: 0; width: min(86vw, 340px); height: 100vh; min-height: 0; visibility: hidden; pointer-events: none; border-radius: 0 14px 14px 0; background: var(--y2w-surface-8); box-shadow: 12px 0 34px var(--y2w-shadow-strong); opacity: 1; transform: translateX(-105%); transition: transform .25s ease, visibility 0s .25s; }
  .is-mobile-open .reader-sidebar, .reader-sidebar-host.is-collapsed.is-mobile-open .reader-sidebar { visibility: visible; pointer-events: auto; transform: translateX(0); transition-delay: 0s; }

  /* ===== 移动端的左右档位 =====
     注意两个断点的**基线不同**：桌面端默认在左（贴左缘的竖条），移动端基线在右
     （右下角的横向药丸，就是上面几条）。所以这里把"左"这一档显式补齐，
     "右"这档补抽屉方向 —— 不依赖基线，左右互换才不会互相打脸。
     移动端抽屉默认是从左侧滑出，因此只需要补 is-right 的镜像。 */
  .reader-sidebar-host.is-left .reader-quick-rail,
  .reader-sidebar-host.is-left .reader-quick-rail.is-expanded,
  .reader-sidebar-host.is-left .reader-quick-rail:not(.is-expanded) {
    left: 12px;
    right: auto;
  }
  /* 移动端基线那条 rotate(180deg) 是按"栏在右侧"摆的，换到左边要还原 */
  .reader-sidebar-host.is-left .reader-quick-toggle svg { transform: none; }

  .reader-sidebar-host.is-right .reader-sidebar,
  .reader-sidebar-host.is-collapsed.is-right .reader-sidebar {
    right: 0;
    left: auto;
    border-radius: 14px 0 0 14px;
    box-shadow: -12px 0 34px var(--y2w-shadow-strong);
    transform: translateX(105%);
  }
  .reader-sidebar-host.is-right.is-mobile-open .reader-sidebar,
  .reader-sidebar-host.is-collapsed.is-right.is-mobile-open .reader-sidebar {
    transform: translateX(0);
  }

  .reader-desktop-only { display: none; }
  .reader-mobile-only { display: inline-flex; }
}

/* 换边的那一帧：抽屉和快捷栏都不做过渡，直接落到目标侧的屏外位置。
   不加这段的话，移动端那个 86vw 宽的抽屉会因为 transform 符号翻转
   （-105% → +105%）而横穿整个屏幕，看着像"整页在挪" —— 见 toggleRailSide。

   必须放在文件末尾：移动端媒体查询里 `.reader-sidebar-host.is-collapsed .reader-sidebar`
   的特异性与这里相同（都是 3 个类），靠源码顺序决胜。 */
.reader-sidebar-host.is-side-switching .reader-sidebar,
.reader-sidebar-host.is-side-switching .reader-quick-rail {
  transition: none;
}
/* One shared dock for reading and assistance, including full-screen reading. */
.reader-sidebar-host .reader-quick-rail.is-expanded {
  border:1px solid var(--line);
  padding:5px; gap:3px; border-radius:28px; opacity:1;
  background:color-mix(in srgb,var(--y2w-bg-card) 91%,transparent);
  box-shadow:0 8px 30px -8px var(--y2w-shadow-mid),inset 0 0 0 2px var(--y2w-bg-2);
  backdrop-filter:blur(18px);
}
.reader-quick-rail.is-expanded button { width:35px; height:35px; border-radius:50%; color:var(--y2w-text) }
.reader-quick-rail.is-expanded button svg { width:17px; height:17px; stroke-width:1.65 }
.reader-quick-rail button[aria-pressed=true] { background:var(--y2w-green-surface); color:var(--y2w-green) }
.reader-quick-rail button.ask-reader, .reader-sidebar button.ask-reader {
  display:inline-grid; place-items:center; padding:0; flex:none; border:0;
  border-radius:50%; color:var(--y2w-paper); cursor:pointer; background:var(--seal);
}
.reader-sidebar button.ask-reader { width:32px; height:32px }
.reader-quick-rail button.ask-reader:hover:not(:disabled), .reader-sidebar button.ask-reader:hover {
  color:var(--y2w-paper); background:var(--y2w-seal-light); box-shadow:0 3px 12px var(--y2w-shadow-soft);
}
.reader-quick-rail button.ask-reader svg.quill,.reader-sidebar button.ask-reader svg.quill {
  width:72%; height:72%; stroke:none
}
.reader-quick-divider { background:var(--line) }
@media(min-width:901px) and (min-height:501px) {
  .reader-sidebar-host .reader-quick-rail.is-expanded { width:47px; max-height:calc(100dvh - 110px); overflow:auto; scrollbar-width:none }
  .reader-sidebar-host.is-right .reader-quick-rail.is-expanded { right:14px }
  .reader-sidebar-host.is-left .reader-quick-rail.is-expanded { left:14px }
}
@media(max-width:900px), (orientation:landscape) and (max-height:500px) and (max-width:1024px) {
  .reader-sidebar-host .reader-quick-rail.is-expanded { width:auto; max-width:calc(100vw - 24px); bottom:calc(14px + env(safe-area-inset-bottom)); gap:2px }
  .reader-quick-rail.is-expanded button { width:clamp(29px,9vw,39px); height:clamp(29px,9vw,39px) }
  .reader-quick-divider { flex:none }
}
:global(body.agent-open .reader-sidebar-host .reader-quick-rail) { visibility:hidden }
</style>
