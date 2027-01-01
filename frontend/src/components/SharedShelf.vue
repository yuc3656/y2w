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
      <router-link v-for="book in selection" :key="book.id" class="volume"
        :to="{ path: '/library/' + book.id, query: { tab: 'shared' } }">
        <BookBinding :book-id="book.id" />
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
import BookBinding from './BookBinding.vue'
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
.shelf-list { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:clamp(12px,1.4vw,24px); padding-top:24px }
.volume { display:flex; gap:20px; text-decoration:none; color:var(--y2w-text-h); align-items:center; animation:reveal-book .4s both }
.volume > div { min-width:0 }
.volume h3 { font:600 16px/1.6 var(--y2w-font); overflow:hidden; display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow-wrap:anywhere; transition:color .25s }
.volume small,.volume p,.shelf-message { font-size:13px; color:var(--y2w-text-muted) }
.volume p { margin-top:5px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
.volume small { display:block; margin-bottom:6px; font-variant-numeric:tabular-nums }
.shelf-message { padding:24px 0 }
.volume { padding:17px 18px; border:1px solid var(--line); border-radius:16px; background:color-mix(in srgb,var(--paper-surface) 70%,transparent); transition:background .3s,box-shadow .3s }
.volume:hover { background:var(--paper-surface); box-shadow:var(--river-shadow) }
.volume small { color:var(--brass); letter-spacing:.04em }
.volume:hover h3 { color:var(--y2w-green) }
@keyframes reveal-book { from { opacity:0; transform:translateY(5px) } }
@media(max-width:940px) {
  .shelf-list { grid-template-columns:1fr; gap:12px }
  .shared-shelf { margin-top:34px }
  .volume { --binding-width:61px; padding:13px 14px }
  .volume { gap:16px }
  .volume h3 { font-size:15px }
  .volume p { display:none }
}
</style>
