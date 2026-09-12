<template>
  <el-popover
    v-model:visible="popoverVisible"
    placement="bottom-end"
    :trigger="['hover', 'click']"
    :width="360"
    :show-after="140"
    :hide-after="120"
    popper-class="reading-history-popper"
    @show="refreshRecent"
  >
    <template #reference>
      <button type="button" class="history-header-btn" title="阅读历史" aria-label="阅读历史">
        <el-icon><Clock /></el-icon>
        <span>历史</span>
      </button>
    </template>

    <section class="history-preview" aria-label="最近阅读">
      <header class="history-preview-header">
        <strong>最近阅读</strong>
        <span v-if="total">共 {{ total }} 条</span>
      </header>
      <div v-if="loading" class="history-preview-state">正在加载...</div>
      <div v-else-if="!items.length" class="history-preview-state">还没有阅读记录</div>
      <div v-else class="history-preview-list">
        <button v-for="item in items" :key="item.id" class="history-preview-item" @click="openItem(item)">
          <span class="history-preview-icon"><el-icon><Document /></el-icon></span>
          <span class="history-preview-copy">
            <strong :title="item.title">{{ item.title }}</strong>
            <small>
              <span v-if="item.library_title">{{ item.library_title }} · </span>{{ relativeTime(item.last_read_at) }}
            </small>
          </span>
        </button>
      </div>
      <button type="button" class="history-preview-more" @click="openAllHistory">
        查看全部历史 <el-icon><ArrowRight /></el-icon>
      </button>
    </section>
  </el-popover>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Clock, Document } from '@element-plus/icons-vue'
import api from '../utils/api.js'

const router = useRouter()
const items = ref([])
const total = ref(0)
const loading = ref(false)
const popoverVisible = ref(false)
const loadedOnce = ref(false)

async function loadRecent({ silent = false } = {}) {
  if (!silent) loading.value = true
  try {
    const data = await api.get('/history/recent')
    items.value = data.items || []
    total.value = data.total || 0
  } catch (error) {
    console.error('加载最近阅读失败:', error)
    items.value = []
    total.value = 0
  } finally {
    loadedOnce.value = true
    if (!silent) loading.value = false
  }
}

function refreshRecent() {
  loadRecent({ silent: loadedOnce.value })
}

function onHistoryUpdated() {
  loadRecent({ silent: true })
}

onMounted(() => {
  loadRecent()
  window.addEventListener('reading-history:updated', onHistoryUpdated)
})

onUnmounted(() => {
  window.removeEventListener('reading-history:updated', onHistoryUpdated)
})

function routeFor(item) {
  const query = {}
  if (item.library_id && item.item_id) {
    query.lib_id = String(item.library_id)
    query.item_id = String(item.item_id)
    query.sort_by = item.reader_sort || 'title'
  }
  return { path: `/task/${item.task_id}`, query }
}

function openItem(item) {
  popoverVisible.value = false
  router.push(routeFor(item))
}

function openAllHistory() {
  popoverVisible.value = false
  router.push('/history')
}

function relativeTime(value) {
  if (!value) return ''
  const diff = Date.now() - new Date(value).getTime()
  if (diff < 60 * 1000) return '刚刚'
  if (diff < 60 * 60 * 1000) return `${Math.floor(diff / 60000)} 分钟前`
  if (diff < 24 * 60 * 60 * 1000) return `${Math.floor(diff / 3600000)} 小时前`
  if (diff < 7 * 24 * 60 * 60 * 1000) return `${Math.floor(diff / 86400000)} 天前`
  return new Date(value).toLocaleDateString('zh-CN')
}
</script>

<style scoped>
.history-header-btn { display: inline-flex; align-items: center; gap: 5px; height: 28px; padding: 0 9px; border: 1px solid var(--y2w-border-soft); border-radius: var(--y2w-r-sm); color: var(--y2w-text); background: var(--y2w-bg-3); cursor: pointer; transition: all var(--y2w-duration) var(--y2w-ease); }
.history-header-btn:hover { color: var(--y2w-text-h); border-color: var(--y2w-green-border); background: var(--y2w-green-surface-soft); }
.history-header-btn span { font-size: 12px; }
.history-preview { color: var(--y2w-text-primary); }
.history-preview-header { display: flex; align-items: center; justify-content: space-between; padding: 2px 2px 10px; border-bottom: 1px solid var(--y2w-border-soft); }
.history-preview-header strong { color: var(--y2w-text-h); font-size: 14px; }
.history-preview-header span { color: var(--y2w-text-muted); font-size: 11px; }
.history-preview-list { max-height: 390px; overflow-y: auto; padding: 5px 0; }
.history-preview-item { display: flex; align-items: center; gap: 10px; width: 100%; padding: 9px 4px; border: 0; border-radius: 7px; text-align: left; color: inherit; background: transparent; cursor: pointer; }
.history-preview-item:hover { background: var(--y2w-green-glow); }
.history-preview-icon { display: inline-flex; align-items: center; justify-content: center; width: 34px; height: 34px; flex: 0 0 34px; border-radius: 8px; color: var(--y2w-green-light); background: var(--y2w-green-surface-soft); }
.history-preview-copy { display: flex; min-width: 0; flex: 1; flex-direction: column; gap: 4px; }
.history-preview-copy strong { overflow: hidden; color: var(--y2w-text-primary); font-size: 12px; font-weight: 550; text-overflow: ellipsis; white-space: nowrap; }
.history-preview-copy small { overflow: hidden; color: var(--y2w-text-muted); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.history-preview-state { padding: 34px 0; color: var(--y2w-text-muted); font-size: 12px; text-align: center; }
.history-preview-more { display: flex; align-items: center; justify-content: center; gap: 4px; width: 100%; padding: 9px 0 2px; border: 0; border-top: 1px solid var(--y2w-border-soft); color: var(--y2w-text-muted); background: transparent; cursor: pointer; font-size: 11px; }
.history-preview-more:hover { color: var(--y2w-green-light); }
@media (max-width: 640px) { .history-header-btn { width: 28px; padding: 0; justify-content: center; } .history-header-btn span { display: none; } }
</style>

<style>
.reading-history-popper.el-popover { max-width: calc(100vw - 20px); padding: 12px !important; border-color: var(--y2w-border-strong) !important; background: var(--y2w-surface-9) !important; box-shadow: 0 14px 40px var(--y2w-shadow-heavy-2) !important; }
</style>
