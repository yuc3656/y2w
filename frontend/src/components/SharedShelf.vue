<template>
  <section class="shared-shelf" aria-labelledby="shelf-title">
    <header class="section-heading">
      <h2 id="shelf-title">共享文档推荐</h2>
      <button v-if="books.length > 3" class="quiet-action" @click="cycle">
        <el-icon><Refresh /></el-icon>换一组
      </button>
      <router-link class="quiet-action" to="/library?tab=shared">全部文集 <el-icon><Right /></el-icon></router-link>
    </header>
    <div v-if="pending" class="shelf-message" role="status">正在加载共享文档…</div>
    <div v-else-if="failed" class="shelf-message" role="status">
      暂时无法加载共享文档。<button class="quiet-action" @click="load">重新加载</button>
    </div>
    <div v-else-if="!books.length" class="shelf-message">目前暂无公开文档</div>
    <div v-else class="shelf-list">
      <router-link v-for="(book, i) in selection" :key="book.id" class="volume"
        :to="{ path: '/library/' + book.id, query: { tab: 'shared' } }">
        <span class="binding" aria-hidden="true">
          <svg viewBox="0 0 84 116" fill="none">
            <circle :cx="[57, 27, 44][i]" :cy="[33, 43, 26][i]" r="11" fill="currentColor" opacity=".85"/>
            <path v-for="j in 18" :key="j" :d="wave(i,j)" stroke="currentColor" stroke-width=".75"/>
          </svg>
        </span>
        <div>
          <small>{{ book.doc_count }} 篇文档</small>
          <h3 :title="book.title">{{ book.title }}</h3>
          <p v-if="book.description && book.description !== book.title">{{ book.description }}</p>
        </div>
      </router-link>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { Refresh, Right } from '@element-plus/icons-vue'
import api from '../utils/api'

const props = defineProps({ exclude: [String, Number] })
const publicBooks = ref([])
const offset = ref(0)
const pending = ref(true)
const failed = ref(false)
const books = computed(() => publicBooks.value.filter(b => String(b.id) !== String(props.exclude)))
const selection = computed(() => {
  const all = books.value
  return all.slice(offset.value).concat(all.slice(0, offset.value)).slice(0, 3)
})
function cycle() {
  offset.value = (offset.value + Math.min(3, books.value.length - 3)) % books.value.length
}
function wave(i, j) {
  const start = [46, 75, 57][i] + j * 3
  const end = [68, 45, 62][i] + j * 2.7
  return 'M0 ' + start + ' C30 ' + (start - 35 + j * 3) + ' 48 ' + (end + 46 - j * 4) + ' 86 ' + end
}
async function load() {
  pending.value = true
  failed.value = false
  try {
    const data = await api.get('/documents/libraries/shared', { params: { page_size: 20, sort_by: 'doc_count' } })
    publicBooks.value = (data.items || []).filter(book => book.is_public !== false && !book.deleted && book.doc_count > 0)
    offset.value = 0
  } catch {
    failed.value = true
  } finally {
    pending.value = false
  }
}
onMounted(load)
</script>

<style scoped>
.shared-shelf { margin:52px auto 24px; width:100%; max-width:1200px }
.shelf-list { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:clamp(18px,3vw,42px); padding-top:24px }
.volume { display:flex; gap:20px; text-decoration:none; color:var(--y2w-text-h); align-items:center; animation:reveal-book .4s both }
.volume > div { min-width:0 }
.volume h3 { font:600 16px/1.6 var(--y2w-font); overflow:hidden; display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow-wrap:anywhere; transition:color .25s }
.volume small,.volume p,.shelf-message { font-size:13px; color:var(--y2w-text-muted) }
.volume p { margin-top:5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
.volume small { display:block; margin-bottom:6px; font-variant-numeric:tabular-nums }
.shelf-message { padding:24px 0 }
.binding { flex:0 0 84px; position:relative; overflow:hidden; aspect-ratio:84/116; border-radius:3px 7px 7px 3px; background:var(--y2w-ink); color:var(--y2w-twilight); box-shadow:0 6px 10px -5px var(--y2w-shadow-strong); transition:transform .3s }
.volume:nth-child(2) .binding { background:var(--y2w-ochre); color:var(--y2w-paper) }
.volume:nth-child(3) .binding { background:var(--y2w-slate); color:var(--y2w-paper) }
.binding::after { content:""; position:absolute; inset:0; background:linear-gradient(90deg,transparent 4%,var(--y2w-shadow-mid) 7%,var(--y2w-inset-hi) 9%,transparent 12%) }
.volume:hover .binding { transform:translateY(-4px) rotate(-2deg) }
.volume:hover h3 { color:var(--y2w-green) }
@keyframes reveal-book { from { opacity:0; transform:translateY(5px) } }
@media(max-width:940px) {
  .shelf-list { grid-template-columns:1fr; gap:20px }
  .shared-shelf { margin-top:34px }
  .binding { flex-basis:60px }
  .volume { gap:16px }
  .volume h3 { font-size:15px }
  .volume p { display:none }
}
</style>
