<template>
  <section v-if="books.length" class="shared-shelf anim-fade-up-d2">
    <header>
      <h2 class="river-title">共享文集</h2>
      <router-link to="/library?tab=shared">浏览全部 <span aria-hidden="true">→</span></router-link>
    </header>
    <div class="shelf-list">
      <router-link v-for="(book, index) in books" :key="book.id"
        :to="{ path: '/library/' + book.id, query: { tab: 'shared' } }">
        <div class="folio" aria-hidden="true"><span>0{{ index + 1 }}</span></div>
        <div class="folio-info">
          <p>{{ book.title }}</p>
          <small>{{ book.doc_count }} 篇文档</small>
        </div>
      </router-link>
    </div>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../utils/api'

const books = ref([])
onMounted(async () => {
  try {
    const data = await api.get('/documents/libraries/shared', {
      params: { page_size: 3, sort_by: 'doc_count' },
    })
    books.value = data.items || []
  } catch {
    // 文集暂时不可用时，不影响转写入口。
  }
})
</script>
