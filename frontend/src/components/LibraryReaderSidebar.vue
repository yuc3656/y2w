<template>
  <div class="reader-sidebar-host" :class="{ 'is-collapsed': collapsed, 'is-mobile-open': mobileOpen }">
    <nav
      class="reader-quick-rail"
      :class="{
        'is-expanded': quickVisible,
        'is-pinned': quickExpanded,
        'is-preview': quickHoverPreview && !quickExpanded,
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
        <span class="reader-quick-divider"></span>
        <button type="button" title="文档目录" aria-label="文档目录" @click="openDocumentDirectory">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h10M4 18h16"/></svg>
        </button>
        <button
          type="button"
          :title="hasNote ? '笔记目录' : '本篇暂无笔记'"
          aria-label="笔记目录"
          :disabled="!hasNote || loading"
          @click="$emit('note-catalog')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14M5 12h14M5 19h14"/><circle cx="3" cy="5" r=".7" fill="currentColor" stroke="none"/><circle cx="3" cy="12" r=".7" fill="currentColor" stroke="none"/><circle cx="3" cy="19" r=".7" fill="currentColor" stroke="none"/></svg>
        </button>
        <button type="button" title="上一篇" aria-label="上一篇" :disabled="!previousItem || loading" @click="selectItem(previousItem)">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m18 15-6-6-6 6"/></svg>
        </button>
        <button type="button" title="下一篇" aria-label="下一篇" :disabled="!nextItem || loading" @click="selectItem(nextItem)">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>
        </button>
      </template>
    </nav>

    <button v-if="mobileOpen" class="reader-mobile-backdrop" type="button" aria-label="关闭目录" @click="mobileOpen = false"></button>

    <aside class="reader-sidebar" aria-label="文档集目录">
        <header class="reader-sidebar-header">
          <div class="reader-library-heading">
            <button type="button" class="reader-back-btn" title="返回文档集" @click="$emit('back')">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
            </button>
            <div>
              <strong>{{ library?.title || '文档目录' }}</strong>
              <span>{{ currentNumber }} / {{ items.length }}</span>
            </div>
          </div>
          <button class="reader-collapse-btn reader-desktop-only" type="button" title="收起目录" @click="setCollapsed(true)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg>
          </button>
          <button class="reader-collapse-btn reader-mobile-only" type="button" title="关闭目录" @click="mobileOpen = false">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
          </button>
        </header>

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
          <div v-if="!filteredItems.length" class="reader-empty">未找到匹配文档</div>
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
    </aside>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'

const props = defineProps({
  library: { type: Object, default: null },
  items: { type: Array, default: () => [] },
  currentItemId: { type: [String, Number], default: null },
  previousItem: { type: Object, default: null },
  nextItem: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  hasNote: { type: Boolean, default: false },
})

const emit = defineEmits(['navigate', 'back', 'note-catalog'])
const keyword = ref('')
const mobileOpen = ref(false)
const collapsed = ref(true)
const quickExpanded = ref(true)
const quickHoverPreview = ref(false)
const listRef = ref(null)
const itemRefs = new Map()

const sequenceById = computed(() => new Map(props.items.map((item, index) => [item.item_id, index + 1])))
const currentNumber = computed(() => sequenceById.value.get(props.currentItemId) || 0)
const filteredItems = computed(() => {
  const query = keyword.value.trim().toLocaleLowerCase()
  if (!query) return props.items
  return props.items.filter(item => `${item.title || ''}\n${item.description || ''}`.toLocaleLowerCase().includes(query))
})
const quickVisible = computed(() => quickExpanded.value || quickHoverPreview.value)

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

function openDocumentDirectory() {
  if (window.matchMedia('(max-width: 900px)').matches) mobileOpen.value = true
  else setCollapsed(false)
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
onMounted(revealCurrentItem)
</script>

<style scoped>
.reader-sidebar-host { width: 292px; flex: 0 0 292px; min-width: 0; margin-right: 18px; align-self: stretch; transition: width .25s ease, flex-basis .25s ease, margin-right .25s ease; }
.reader-sidebar-host.is-collapsed { width: 0; flex-basis: 0; margin-right: 0; }
.reader-sidebar { position: sticky; top: 62px; align-self: flex-start; height: calc(100vh - 78px); display: flex; flex-direction: column; overflow: hidden; border: 1px solid rgba(255,255,255,.08); border-radius: 14px; background: rgba(24,24,24,.78); box-shadow: 0 12px 35px rgba(0,0,0,.2), inset 0 1px 0 rgba(255,255,255,.04); backdrop-filter: blur(18px); transition: opacity .2s ease, background .2s ease, box-shadow .2s ease; }
.reader-sidebar button, .reader-sidebar input { font-family: var(--y2w-font); }
.reader-sidebar svg, .reader-quick-rail svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.is-collapsed .reader-sidebar { visibility: hidden; pointer-events: none; opacity: 0; }
.reader-quick-rail { position: fixed; z-index: 60; top: 50%; left: 0; width: 38px; display: none; flex-direction: column; align-items: center; gap: 3px; padding: 5px 3px; border: 1px solid rgba(255,255,255,.07); border-left: 0; border-radius: 0 11px 11px 0; background: rgba(24,24,24,.38); box-shadow: 0 8px 22px rgba(0,0,0,.18), inset 0 1px 0 rgba(255,255,255,.04); opacity: .46; backdrop-filter: blur(12px); transform: translateY(-50%); transition: left .2s ease, width .2s ease, opacity .2s ease, background .2s ease, box-shadow .2s ease; }
.is-collapsed .reader-quick-rail { display: flex; }
.reader-quick-rail.is-expanded { left: 8px; border-left: 1px solid rgba(255,255,255,.07); border-radius: 11px; background: rgba(24,24,24,.46); opacity: .62; }
.reader-quick-rail.is-expanded.is-preview { left: 0; border-left: 0; border-radius: 0 11px 11px 0; }
.reader-quick-rail:hover, .reader-quick-rail:focus-within { border-color: rgba(42,219,92,.18); background: rgba(24,24,24,.76); box-shadow: 0 10px 28px rgba(0,0,0,.28); opacity: .96; }
.reader-quick-rail:not(.is-expanded) { width: 25px; padding-right: 0; padding-left: 0; }
.reader-quick-rail:not(.is-expanded):focus-within { background: rgba(24,24,24,.46); box-shadow: 0 8px 22px rgba(0,0,0,.2); opacity: .62; }
.reader-quick-rail button { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; flex: 0 0 auto; padding: 0; border: 0; border-radius: 8px; color: var(--y2w-text-muted); background: transparent; cursor: pointer; transition: color .18s ease, background .18s ease; }
.reader-quick-rail:not(.is-expanded) button { width: 24px; border-radius: 0 7px 7px 0; }
.reader-quick-rail button:hover:not(:disabled) { color: var(--y2w-green-light); background: rgba(42,219,92,.1); }
.reader-quick-rail button:focus-visible { outline: 1px solid rgba(42,219,92,.55); outline-offset: -1px; }
.reader-quick-rail button:disabled { opacity: .28; cursor: not-allowed; }
.reader-quick-divider { width: 18px; height: 1px; margin: 2px 0; background: rgba(255,255,255,.09); }
.reader-sidebar-header { display: flex; align-items: center; gap: 8px; padding: 12px; border-bottom: 1px solid rgba(255,255,255,.06); }
.reader-library-heading { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0; }
.reader-library-heading > div { display: flex; flex-direction: column; min-width: 0; }
.reader-library-heading strong { overflow: hidden; color: var(--y2w-text-h); font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.reader-library-heading span { margin-top: 2px; color: var(--y2w-text-muted); font-size: 11px; }
.reader-back-btn, .reader-collapse-btn { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; flex: 0 0 auto; border: 1px solid rgba(255,255,255,.08); border-radius: 7px; color: var(--y2w-text-muted); background: rgba(255,255,255,.03); cursor: pointer; }
.reader-back-btn:hover, .reader-collapse-btn:hover { color: var(--y2w-green); border-color: rgba(42,219,92,.25); }
.reader-search { display: flex; align-items: center; gap: 7px; margin: 10px; padding: 0 10px; height: 34px; border: 1px solid rgba(255,255,255,.08); border-radius: 8px; color: var(--y2w-text-muted); background: rgba(0,0,0,.16); }
.reader-search input { width: 100%; min-width: 0; border: 0; outline: 0; color: var(--y2w-text); background: transparent; font-size: 12px; }
.reader-search input::placeholder { color: #707070; }
.reader-search button { border: 0; color: var(--y2w-text-muted); background: transparent; cursor: pointer; font-size: 17px; }
.reader-item-list { flex: 1; min-height: 0; overflow-y: auto; padding: 0 8px 8px; scrollbar-width: thin; scrollbar-color: rgba(255,255,255,.16) transparent; }
.reader-item-list::-webkit-scrollbar { width: 6px; }
.reader-item-list::-webkit-scrollbar-track { background: transparent; }
.reader-item-list::-webkit-scrollbar-thumb { border: 1px solid transparent; border-radius: 6px; background: rgba(255,255,255,.16); background-clip: padding-box; }
.reader-item-list::-webkit-scrollbar-thumb:hover { background: rgba(42,219,92,.28); background-clip: padding-box; }
.reader-item { display: flex; align-items: center; gap: 8px; width: 100%; padding: 9px 8px; border: 1px solid transparent; border-radius: 8px; text-align: left; color: var(--y2w-text); background: transparent; cursor: pointer; transition: background .18s ease, border-color .18s ease; }
.reader-item:hover { background: rgba(255,255,255,.045); }
.reader-item.active { border-color: rgba(42,219,92,.18); background: rgba(42,219,92,.075); }
.reader-item:disabled { cursor: wait; }
.reader-item-number { width: 25px; flex: 0 0 25px; color: #717171; font: 10px var(--y2w-font-mono); text-align: right; }
.reader-item-copy { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.reader-item-copy strong, .reader-item-copy small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.reader-item-copy strong { color: inherit; font-size: 12px; font-weight: 500; }
.reader-item-copy small { margin-top: 3px; color: #777; font-size: 10px; }
.reader-item.active .reader-item-copy strong { color: var(--y2w-green-light); }
.reader-current-dot { width: 6px; height: 6px; flex: 0 0 6px; border-radius: 50%; background: var(--y2w-green); box-shadow: 0 0 8px rgba(42,219,92,.45); }
.reader-empty { padding: 28px 10px; color: var(--y2w-text-muted); font-size: 12px; text-align: center; }
.reader-navigation { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; padding: 10px; border-top: 1px solid rgba(255,255,255,.06); }
.reader-navigation button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; height: 32px; border: 1px solid rgba(255,255,255,.09); border-radius: 8px; color: var(--y2w-text); background: rgba(255,255,255,.04); cursor: pointer; font-size: 11px; }
.reader-navigation button:hover:not(:disabled) { color: var(--y2w-green-light); border-color: rgba(42,219,92,.25); background: rgba(42,219,92,.07); }
.reader-navigation button:disabled { opacity: .35; cursor: not-allowed; }
.reader-mobile-backdrop, .reader-mobile-only { display: none; }

@media (max-width: 900px) {
  .reader-sidebar-host, .reader-sidebar-host.is-collapsed { width: 0; flex-basis: 0; margin-right: 0; }
  .reader-quick-rail, .is-collapsed .reader-quick-rail { top: auto; right: 12px; bottom: 18px; left: auto; width: 38px; min-height: 38px; display: flex; flex-direction: row; justify-content: center; padding: 3px; border: 1px solid rgba(255,255,255,.08); border-radius: 20px; background: rgba(24,24,24,.58); opacity: .68; transform: none; transition: width .2s ease, opacity .2s ease, background .2s ease, box-shadow .2s ease; }
  .reader-quick-rail.is-expanded { right: 12px; left: auto; width: auto; border-radius: 20px; background: rgba(24,24,24,.72); opacity: .78; }
  .reader-quick-rail:not(.is-expanded) { width: 44px; min-height: 34px; padding: 2px 4px; border-radius: 10px; }
  .reader-quick-rail:not(.is-expanded) button { width: 34px; height: 28px; border-radius: 8px; }
  .reader-quick-divider { width: 1px; height: 18px; margin: 0 2px; }
  .reader-quick-toggle svg { transform: rotate(180deg); }
  .is-mobile-open .reader-quick-rail { display: none; }
  .reader-mobile-backdrop { position: fixed; inset: 0; z-index: 79; display: block; border: 0; background: rgba(0,0,0,.58); }
  .reader-sidebar, .reader-sidebar-host.is-collapsed .reader-sidebar { position: fixed; z-index: 80; top: 0; bottom: 0; left: 0; width: min(86vw, 340px); height: 100vh; min-height: 0; visibility: visible; pointer-events: auto; border-radius: 0 14px 14px 0; background: rgba(24,24,24,.94); box-shadow: 12px 0 34px rgba(0,0,0,.32); opacity: 1; transform: translateX(-105%); transition: transform .25s ease; }
  .is-mobile-open .reader-sidebar, .reader-sidebar-host.is-collapsed.is-mobile-open .reader-sidebar { transform: translateX(0); }
  .reader-desktop-only { display: none; }
  .reader-mobile-only { display: inline-flex; }
}
</style>
