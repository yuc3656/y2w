<template>
  <div class="agent-card" :class="`agent-card--${card.type}`">
    <!-- 搜索结果 -->
    <template v-if="card.type === 'search_results'">
      <div class="agent-card-head">
        <el-icon><Search /></el-icon>
        <span>找到 {{ (card.items || []).length }} 个相关结果</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="(item, idx) in card.items" :key="`${item.result_key || item.task_id || idx}`" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openItem(item)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span v-if="item.is_mine" class="tag tag-mine">我的</span>
              <span v-else-if="item.is_public" class="tag tag-public">公开</span>
              <span v-else class="tag tag-shared">共享</span>
              <span v-if="item.library_title" class="tag tag-lib">{{ item.library_title }}</span>
            </span>
          </button>
          <p v-if="snippetOf(item)" class="agent-card-snippet">{{ snippetOf(item) }}</p>
        </li>
      </ul>
    </template>

    <!-- 任务列表 -->
    <template v-else-if="card.type === 'task_list'">
      <div class="agent-card-head">
        <el-icon><Tickets /></el-icon>
        <span>最近 {{ (card.items || []).length }} 个任务</span>
      </div>
      <ul class="agent-card-list">
        <li v-for="item in card.items || []" :key="item.task_id" class="agent-card-item">
          <button type="button" class="agent-card-link" @click="openTask(item.task_id)">
            <span class="agent-card-title">{{ item.title || '(无标题)' }}</span>
            <span class="agent-card-tags">
              <span class="tag" :class="statusClass(item.status)">{{ item.status_label || item.status }}</span>
            </span>
          </button>
        </li>
      </ul>
    </template>

    <!-- 单个任务 -->
    <template v-else-if="card.type === 'task'">
      <div class="agent-card-head">
        <el-icon><Tickets /></el-icon>
        <span>任务已创建</span>
      </div>
      <button type="button" class="agent-card-link" @click="openTask(card.task_id)">
        <span class="agent-card-title">{{ card.title || card.task_id }}</span>
        <span class="agent-card-tags">
          <span class="tag tag-mine">{{ card.status || '已提交' }}</span>
        </span>
      </button>
    </template>
  </div>
</template>

<script setup>
import { Search, Tickets } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'

const props = defineProps({
  card: { type: Object, required: true },
})
const emit = defineEmits(['navigate'])
const router = useRouter()

function snippetOf(item) {
  const segs = item.snippet_segments || []
  const text = segs.length
    ? segs.map(seg => seg.text).join('')
    : (item.snippet || '')
  return (text || '').replace(/\s+/g, ' ').trim().slice(0, 120)
}

function statusClass(status) {
  if (status === 'completed') return 'tag-done'
  if (status === 'failed') return 'tag-failed'
  return 'tag-running'
}

function openTask(taskId) {
  if (!taskId) return
  emit('navigate')
  router.push(`/task/${taskId}`)
}

function openItem(item) {
  if (item.result_type === 'document' && item.library_id && item.item_id) {
    emit('navigate')
    router.push({
      path: `/library/${item.library_id}`,
      query: { item: String(item.item_id) },
    })
    return
  }
  openTask(item.task_id)
}
</script>

<style scoped>
.agent-card {
  margin-top: 8px;
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-sm);
  background: var(--y2w-panel-bg-soft);
  overflow: hidden;
}
.agent-card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  font-size: 12px;
  color: var(--y2w-text-muted);
  border-bottom: 1px solid var(--y2w-border-soft);
  background: var(--y2w-bg-1);
}
.agent-card-list {
  list-style: none;
  margin: 0;
  padding: 4px;
  max-height: 260px;
  overflow-y: auto;
}
.agent-card-item + .agent-card-item {
  border-top: 1px dashed var(--y2w-border-soft);
}
.agent-card-link {
  display: flex;
  align-items: baseline;
  gap: 8px;
  width: 100%;
  padding: 6px;
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: 4px;
  cursor: pointer;
  color: var(--y2w-text);
  font-family: var(--y2w-font);
}
.agent-card-link:hover {
  background: var(--y2w-bg-3);
  color: var(--y2w-green);
}
.agent-card-title {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.agent-card-tags {
  display: inline-flex;
  gap: 4px;
  flex: none;
}
.tag {
  font-size: 10px;
  line-height: 15px;
  padding: 0 5px;
  border-radius: 7px;
  border: 1px solid var(--y2w-border-soft);
  color: var(--y2w-text-muted);
  white-space: nowrap;
  max-width: 90px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tag-mine { color: var(--y2w-green); border-color: var(--y2w-green-border); }
.tag-public { color: var(--y2w-text); border-color: var(--y2w-border-strong); }
.tag-shared { color: var(--y2w-text-muted); }
.tag-lib { color: var(--y2w-text-muted); border-style: dashed; max-width: 110px; }
.tag-done { color: var(--y2w-green); border-color: var(--y2w-green-border); }
.tag-failed { color: var(--y2w-danger-2); border-color: currentColor; }
.tag-running { color: var(--y2w-warning-2); border-color: currentColor; }
.agent-card-snippet {
  margin: 0 6px 6px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--y2w-text-muted);
}
</style>
