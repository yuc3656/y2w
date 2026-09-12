<template>
  <div class="history-view">
    <el-page-header class="anim-fade-up clean-back" @back="router.back()">
      <template #content><span class="page-title">阅读历史</span></template>
    </el-page-header>

    <section class="history-toolbar anim-fade-up">
      <el-input v-model="keyword" clearable placeholder="搜索标题或文档描述" class="history-search">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="period-tabs" aria-label="时间范围">
        <button v-for="option in periodOptions" :key="option.value" :class="{ active: period === option.value }" @click="selectPeriod(option.value)">{{ option.label }}</button>
      </div>
      <el-date-picker
        v-model="customDates"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        unlink-panels
        class="history-date-picker"
        @change="selectCustomRange"
      />
    </section>

    <div class="history-summary">{{ loading ? '正在加载...' : `共 ${total} 条阅读记录` }}</div>

    <div v-loading="loading" class="history-content">
      <el-empty v-if="!loading && !items.length" :description="keyword || period !== 'all' ? '没有匹配的阅读记录' : '还没有阅读记录'" :image-size="76" />
      <section v-for="group in groups" :key="group.key" class="history-group anim-fade-up">
        <h2>{{ group.label }} <span>{{ group.items.length }}</span></h2>
        <div class="history-list">
          <button v-for="item in group.items" :key="item.id" class="history-item" @click="openItem(item)">
            <span class="history-item-icon"><el-icon><Document /></el-icon></span>
            <span class="history-item-main">
              <strong :title="item.title">{{ item.title }}</strong>
              <span v-if="item.description" class="history-item-description" :title="item.description">{{ item.description }}</span>
              <span v-else class="history-item-description is-empty">暂无文档描述</span>
            </span>
            <span class="history-item-meta">
              <span v-if="item.library_title">{{ item.library_title }}</span>
              <time>{{ formatReadTime(item.last_read_at) }}</time>
            </span>
            <el-icon class="history-item-arrow"><ArrowRight /></el-icon>
          </button>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Document, Search } from '@element-plus/icons-vue'
import api from '../utils/api.js'

const router = useRouter()
const items = ref([])
const total = ref(0)
const loading = ref(false)
const keyword = ref('')
const period = ref('all')
const customDates = ref([])
let searchTimer = null
let requestSequence = 0

const periodOptions = [
  { value: 'all', label: '全部' },
  { value: 'today', label: '今天' },
  { value: '3days', label: '近三天' },
  { value: '7days', label: '近一周' },
]

function startOfDay(date = new Date()) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate())
}

function addDays(date, days) {
  const result = new Date(date)
  result.setDate(result.getDate() + days)
  return result
}

function localIso(date) {
  const pad = value => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function queryRange() {
  const today = startOfDay()
  if (period.value === 'today') return [today, addDays(today, 1)]
  if (period.value === '3days') return [addDays(today, -2), addDays(today, 1)]
  if (period.value === '7days') return [addDays(today, -6), addDays(today, 1)]
  if (period.value === 'custom' && customDates.value?.length === 2) {
    const [start, end] = customDates.value.map(value => {
      const [year, month, day] = value.split('-').map(Number)
      return new Date(year, month - 1, day)
    })
    return [start, addDays(end, 1)]
  }
  return [null, null]
}

async function loadHistory() {
  const currentRequest = ++requestSequence
  loading.value = true
  const [startAt, endAt] = queryRange()
  const params = { page: 1, page_size: 100 }
  if (keyword.value.trim()) params.keyword = keyword.value.trim()
  if (startAt) params.start_at = localIso(startAt)
  if (endAt) params.end_at = localIso(endAt)
  try {
    const data = await api.get('/history', { params })
    if (currentRequest !== requestSequence) return
    items.value = data.items || []
    total.value = data.total || 0
  } catch (error) {
    if (currentRequest !== requestSequence) return
    console.error('加载阅读历史失败:', error)
    items.value = []
    total.value = 0
  } finally {
    if (currentRequest === requestSequence) loading.value = false
  }
}

function selectPeriod(value) {
  period.value = value
  customDates.value = []
  loadHistory()
}

function selectCustomRange(value) {
  if (!value?.length) {
    period.value = 'all'
  } else {
    period.value = 'custom'
  }
  loadHistory()
}

watch(keyword, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(loadHistory, 300)
})

const groups = computed(() => {
  const today = startOfDay()
  const threeDaysAgo = addDays(today, -2)
  const sevenDaysAgo = addDays(today, -6)
  const definitions = [
    { key: 'today', label: '今天', items: [] },
    { key: 'three-days', label: '三天内', items: [] },
    { key: 'week', label: '一周内', items: [] },
    { key: 'older', label: '更久以前', items: [] },
  ]
  for (const item of items.value) {
    const readAt = new Date(item.last_read_at)
    if (readAt >= today) definitions[0].items.push(item)
    else if (readAt >= threeDaysAgo) definitions[1].items.push(item)
    else if (readAt >= sevenDaysAgo) definitions[2].items.push(item)
    else definitions[3].items.push(item)
  }
  return definitions.filter(group => group.items.length)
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
  router.push(routeFor(item))
}

function formatReadTime(value) {
  if (!value) return ''
  return new Date(value).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(() => {
  loadHistory()
  nextTick(() => {
    document.querySelectorAll('.clean-back .el-page-header__back').forEach(el => {
      el.removeAttribute('role')
      el.removeAttribute('tabindex')
    })
  })
})
</script>

<style scoped>
.history-view { width: min(1040px, 100%); margin: 0 auto; }
.page-title { color: var(--y2w-text-h); font-size: 18px; font-weight: 700; }
.history-toolbar { display: flex; align-items: center; gap: 12px; margin-top: 22px; padding: 14px; border: 1px solid var(--y2w-border-soft); border-radius: 12px; background: var(--y2w-surface-2); }
.history-search { width: 280px; }
.period-tabs { display: flex; align-items: center; padding: 3px; border: 1px solid var(--y2w-glass-border); border-radius: 9px; background: var(--y2w-overlay-2); }
.period-tabs button { height: 30px; padding: 0 12px; border: 0; border-radius: 6px; color: var(--y2w-text-muted); background: transparent; cursor: pointer; font-size: 12px; }
.period-tabs button:hover { color: var(--y2w-text-primary); }
.period-tabs button.active { color: var(--y2w-green-light); background: var(--y2w-green-surface-soft); }
.history-date-picker { width: 250px !important; margin-left: auto; }
.history-summary { margin: 18px 2px 10px; color: var(--y2w-text-muted); font-size: 11px; }
.history-content { min-height: 240px; }
.history-group { margin-bottom: 24px; }
.history-group h2 { display: flex; align-items: center; gap: 7px; margin: 0 0 9px; color: var(--y2w-text-h); font-size: 14px; }
.history-group h2 span { display: inline-flex; align-items: center; justify-content: center; min-width: 20px; height: 18px; padding: 0 5px; border-radius: 9px; color: var(--y2w-text-muted); background: var(--y2w-bg-5); font-size: 9px; font-weight: 500; }
.history-list { overflow: hidden; border: 1px solid var(--y2w-border-soft); border-radius: 12px; background: var(--y2w-surface-1); }
.history-item { display: flex; align-items: center; gap: 13px; width: 100%; min-height: 78px; padding: 13px 16px; border: 0; border-bottom: 1px solid var(--y2w-glass-border); text-align: left; color: inherit; background: transparent; cursor: pointer; transition: background .18s ease; }
.history-item:last-child { border-bottom: 0; }
.history-item:hover { background: var(--y2w-green-glow); }
.history-item-icon { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; flex: 0 0 44px; border-radius: 10px; color: var(--y2w-green-light); background: linear-gradient(145deg, var(--y2w-green-muted), var(--y2w-grad-hi-2)); font-size: 20px; }
.history-item-main { display: flex; min-width: 0; flex: 1; flex-direction: column; gap: 6px; }
.history-item-main strong, .history-item-description { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-item-main strong { color: var(--y2w-text-primary); font-size: 13px; font-weight: 600; }
.history-item-description { color: var(--y2w-text-muted); font-size: 11px; }
.history-item-description.is-empty { opacity: .55; }
.history-item-meta { display: flex; width: 160px; flex: 0 0 160px; flex-direction: column; align-items: flex-end; gap: 6px; color: var(--y2w-text-muted); font-size: 10px; }
.history-item-meta span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-item-meta time { font-family: var(--y2w-font-mono); }
.history-item-arrow { color: var(--y2w-text-muted-3); }
.history-item:hover .history-item-arrow { color: var(--y2w-green-light); }
@media (max-width: 800px) { .history-toolbar { flex-wrap: wrap; } .history-search { width: 100%; } .history-date-picker { width: 100% !important; margin-left: 0; } }
@media (max-width: 640px) { .history-toolbar { padding: 10px; } .period-tabs { width: 100%; } .period-tabs button { flex: 1; padding: 0 4px; } .history-item { gap: 10px; padding: 11px; } .history-item-icon { width: 38px; height: 38px; flex-basis: 38px; } .history-item-meta { width: 82px; flex-basis: 82px; } .history-item-meta span { display: none; } }
</style>
