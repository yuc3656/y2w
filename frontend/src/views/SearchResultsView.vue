<template>
  <div class="search-results-view">
    <section class="search-hero anim-fade-up">
      <div class="hero-copy">
        <p class="hero-kicker">全文检索</p>
        <h1>搜索文档</h1>
        <p>覆盖文档与未归档转写的标题、描述和正文</p>
      </div>
      <form class="page-search" @submit.prevent="submitSearch">
        <el-input
          v-model="inputKeyword"
          size="large"
          clearable
          autocomplete="off"
          placeholder="输入标题、描述或正文关键词"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button class="search-submit" native-type="submit" :loading="loading">搜索</el-button>
      </form>
    </section>

    <section class="results-panel anim-fade-up" v-loading="loading">
      <div v-if="errorMessage && !loading" class="search-error">
        <el-icon><WarningFilled /></el-icon>
        <h2>暂时无法搜索</h2>
        <p>{{ errorMessage }}</p>
        <el-button class="retry-btn" @click="loadResults">重新尝试</el-button>
      </div>

      <template v-else>
        <div class="results-heading">
          <div>
            <span class="results-label">搜索结果</span>
            <strong v-if="!loading">找到 {{ total }} 条相关内容</strong>
          </div>
          <span v-if="keyword" class="query-label">“{{ keyword }}”</span>
        </div>

        <div v-if="items.length" class="result-list">
          <button
            v-for="item in items"
            :key="item.result_key"
            type="button"
            class="result-card"
            @click="openDocument(item)"
          >
            <div class="result-cover">
              <img v-if="item.cover_path" :src="item.cover_path" alt="" />
              <div v-else class="result-cover-default">
                <el-icon><Document /></el-icon>
              </div>
            </div>

            <div class="result-content">
              <div class="result-title-row">
                <h2 class="result-title">
                  <span
                    v-for="(segment, index) in item.title_segments"
                    :key="index"
                    :class="{ 'matched-text': segment.matched }"
                  >{{ segment.text }}</span>
                </h2>
                <span class="source-badge" :class="sourceBadgeClass(item)">
                  {{ sourceBadgeLabel(item) }}
                </span>
              </div>

              <p v-if="item.description" class="result-description">
                <span
                  v-for="(segment, index) in item.description_segments"
                  :key="index"
                  :class="{ 'matched-text': segment.matched }"
                >{{ segment.text }}</span>
              </p>

              <p v-if="item.snippet_segments?.length" class="result-snippet">
                <span class="snippet-label">正文</span>
                <span
                  v-for="(segment, index) in item.snippet_segments"
                  :key="index"
                  :class="{ 'matched-text': segment.matched }"
                >{{ segment.text }}</span>
              </p>
              <p v-else class="result-snippet result-snippet--empty">
                <span class="snippet-label">正文</span>暂无可预览内容
              </p>

              <div class="result-meta">
                <span v-if="item.library_title"><el-icon><Collection /></el-icon>{{ item.library_title }}</span>
                <span v-if="item.owner_name"><el-icon><User /></el-icon>{{ item.owner_name }}</span>
                <span v-if="item.matched_fields?.length" class="matched-fields">
                  命中{{ matchedFieldLabel(item.matched_fields) }}
                </span>
              </div>
            </div>

            <el-icon class="result-arrow"><ArrowRight /></el-icon>
          </button>
        </div>

        <div v-if="total > pageSize" class="search-pagination">
          <el-pagination
            layout="prev, pager, next"
            :total="total"
            :page-size="pageSize"
            :current-page="page"
            @current-change="changePage"
          />
        </div>
      </template>
    </section>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, Collection, Document, Search, User, WarningFilled } from '@element-plus/icons-vue'
import api from '../utils/api.js'

const route = useRoute()
const router = useRouter()
const inputKeyword = ref('')
const keyword = ref('')
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const errorMessage = ref('')
let requestSequence = 0

function matchedFieldLabel(fields) {
  const labels = { title: '标题', description: '描述', body: '正文' }
  return fields.map(field => labels[field] || field).join('、')
}

function sourceBadgeLabel(item) {
  if (item.result_type === 'task') return '未归档转写'
  if (item.is_mine) return '我的文档'
  if (item.is_public) return '公开文档'
  return '管理员可见'
}

function sourceBadgeClass(item) {
  if (item.result_type === 'task') return 'task'
  if (item.is_mine) return 'mine'
  if (item.is_public) return 'public'
  return 'staff'
}

async function loadResults() {
  const query = keyword.value.trim()
  if (!query) return
  const sequence = ++requestSequence
  loading.value = true
  errorMessage.value = ''
  try {
    const data = await api.get('/documents/search', {
      params: { keyword: query, page: page.value, page_size: pageSize },
      skipAuthPrompt: true,
    })
    if (sequence !== requestSequence) return
    items.value = data.items || []
    total.value = data.total || 0

    if (!items.value.length && page.value > 1 && total.value > 0) {
      await router.replace({ path: '/search', query: { q: query } })
      return
    }
    if (!items.value.length && total.value === 0) {
      ElMessage.info('未找到相关文档，已为你展示公开文档集')
      await router.replace({ path: '/library', query: { tab: 'shared' } })
    }
  } catch (error) {
    if (sequence !== requestSequence) return
    items.value = []
    total.value = 0
    errorMessage.value = error.status === 503
      ? '全文搜索服务暂不可用，请稍后重试。'
      : (error.message || '搜索失败，请稍后重试。')
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function submitSearch() {
  const query = inputKeyword.value.trim()
  if (!query) {
    ElMessage.warning('请输入搜索内容')
    return
  }
  if (query === keyword.value && page.value === 1) {
    loadResults()
    return
  }
  router.push({ path: '/search', query: { q: query } })
}

function changePage(nextPage) {
  router.push({ path: '/search', query: { q: keyword.value, page: nextPage } })
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function openDocument(item) {
  if (item.result_type === 'task') {
    router.push({ name: 'TaskDetail', params: { taskId: item.task_id } })
    return
  }
  router.push({
    name: 'TaskDetail',
    params: { taskId: item.task_id },
    query: {
      lib_id: item.library_id,
      item_id: item.item_id,
      sort_by: 'title',
    },
  })
}

watch(
  () => [route.query.q, route.query.page],
  ([queryValue, pageValue]) => {
    const nextKeyword = String(queryValue || '').trim()
    if (!nextKeyword) {
      router.replace({ path: '/library', query: { tab: 'shared' } })
      return
    }
    inputKeyword.value = nextKeyword
    keyword.value = nextKeyword
    page.value = Math.max(1, Number.parseInt(pageValue, 10) || 1)
    loadResults()
  },
  { immediate: true },
)
</script>

<style scoped>
.search-results-view {
  width: min(1080px, 100%);
  margin: 0 auto;
}

.search-hero {
  display: grid;
  grid-template-columns: minmax(220px, 0.7fr) minmax(360px, 1.3fr);
  align-items: end;
  gap: 40px;
  padding: 34px 36px;
  border: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 18px;
  background:
    radial-gradient(circle at 12% 18%, rgba(42, 219, 92, 0.12), transparent 38%),
    rgba(14, 17, 15, 0.82);
  box-shadow: 0 20px 55px rgba(0, 0, 0, 0.22);
}

.hero-kicker {
  margin: 0 0 8px;
  color: var(--y2w-primary, #2adb5c);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.16em;
}

.hero-copy h1 {
  margin: 0;
  color: var(--y2w-text-h);
  font-size: clamp(27px, 4vw, 38px);
}

.hero-copy > p:last-child {
  margin: 10px 0 0;
  color: var(--y2w-text-secondary);
  font-size: 14px;
}

.page-search {
  display: flex;
  gap: 10px;
}

.page-search :deep(.el-input__wrapper) {
  min-height: 46px;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 12px;
  background: rgba(4, 7, 5, 0.76);
  box-shadow: none;
}

.page-search :deep(.el-input__wrapper.is-focus) {
  border-color: rgba(42, 219, 92, 0.46);
  box-shadow: 0 0 0 3px rgba(42, 219, 92, 0.08);
}

.search-submit,
.retry-btn {
  min-width: 88px;
  min-height: 44px;
  border: 1px solid rgba(42, 219, 92, 0.44);
  border-radius: 11px;
  color: #caffd7;
  background: rgba(42, 219, 92, 0.12);
}

.results-panel {
  min-height: 260px;
  margin-top: 18px;
  padding: 24px;
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 16px;
  background: rgba(11, 14, 12, 0.72);
}

.results-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.results-heading > div {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.results-label {
  color: var(--y2w-text-secondary);
  font-size: 12px;
}

.results-heading strong {
  color: var(--y2w-text-h);
  font-size: 16px;
}

.query-label {
  max-width: 45%;
  overflow: hidden;
  color: rgba(202, 255, 215, 0.7);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.result-card {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr) 24px;
  align-items: center;
  gap: 18px;
  width: 100%;
  padding: 15px;
  border: 1px solid rgba(255, 255, 255, 0.055);
  border-radius: 13px;
  color: inherit;
  text-align: left;
  background: rgba(255, 255, 255, 0.022);
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease, transform 0.18s ease;
}

.result-card:hover {
  transform: translateY(-1px);
  border-color: rgba(42, 219, 92, 0.22);
  background: rgba(42, 219, 92, 0.035);
}

.result-cover {
  width: 118px;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 9px;
  background: #0a0d0b;
}

.result-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.result-cover-default {
  display: grid;
  width: 100%;
  height: 100%;
  place-items: center;
  color: rgba(42, 219, 92, 0.52);
  background: linear-gradient(145deg, rgba(42, 219, 92, 0.1), rgba(255, 255, 255, 0.015));
  font-size: 25px;
}

.result-content {
  min-width: 0;
}

.result-title-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.result-title {
  min-width: 0;
  margin: 0;
  overflow: hidden;
  color: var(--y2w-text-h);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.45;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-badge {
  flex: 0 0 auto;
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 10px;
  line-height: 18px;
}

.source-badge.mine {
  color: #bfffcf;
  background: rgba(42, 219, 92, 0.12);
}

.source-badge.public {
  color: #bfc9c2;
  background: rgba(255, 255, 255, 0.06);
}

.source-badge.task {
  color: #c9dcff;
  background: rgba(91, 138, 255, 0.13);
}

.source-badge.staff {
  color: #f2d49a;
  background: rgba(213, 168, 79, 0.13);
}

.result-description,
.result-snippet {
  display: -webkit-box;
  margin: 7px 0 0;
  overflow: hidden;
  color: var(--y2w-text-secondary);
  font-size: 13px;
  line-height: 1.65;
  -webkit-box-orient: vertical;
}

.result-description {
  -webkit-line-clamp: 1;
}

.result-snippet {
  color: rgba(214, 224, 217, 0.74);
  -webkit-line-clamp: 2;
}

.result-snippet--empty {
  color: rgba(214, 224, 217, 0.38);
}

.snippet-label {
  margin-right: 8px;
  color: rgba(255, 255, 255, 0.38);
  font-size: 11px;
}

.matched-text {
  color: var(--y2w-primary, #2adb5c);
  font-weight: 700;
}

.result-meta {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 10px;
  overflow: hidden;
  color: rgba(255, 255, 255, 0.38);
  font-size: 11px;
}

.result-meta > span {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  gap: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.matched-fields {
  color: rgba(42, 219, 92, 0.55);
}

.result-arrow {
  color: rgba(255, 255, 255, 0.2);
  transition: color 0.18s ease, transform 0.18s ease;
}

.result-card:hover .result-arrow {
  transform: translateX(2px);
  color: var(--y2w-primary, #2adb5c);
}

.search-pagination {
  display: flex;
  justify-content: center;
  margin-top: 24px;
}

.search-error {
  display: flex;
  min-height: 230px;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  color: rgba(255, 255, 255, 0.36);
  text-align: center;
}

.search-error > .el-icon {
  color: #d5a84f;
  font-size: 30px;
}

.search-error h2 {
  margin: 14px 0 5px;
  color: var(--y2w-text-h);
  font-size: 18px;
}

.search-error p {
  margin: 0 0 18px;
  font-size: 13px;
}

@media (max-width: 720px) {
  .search-hero {
    grid-template-columns: 1fr;
    gap: 22px;
    padding: 24px 18px;
  }

  .results-panel {
    padding: 16px 12px;
  }

  .result-card {
    grid-template-columns: 78px minmax(0, 1fr);
    gap: 12px;
    padding: 12px;
  }

  .result-cover {
    width: 78px;
  }

  .result-arrow {
    display: none;
  }

  .result-title-row {
    flex-wrap: wrap;
    gap: 5px 8px;
  }

  .result-title {
    width: 100%;
    font-size: 14px;
  }

  .result-description {
    display: none;
  }

  .result-snippet {
    margin-top: 5px;
    font-size: 12px;
    -webkit-line-clamp: 2;
  }

  .result-meta {
    gap: 9px;
    margin-top: 7px;
  }

  .matched-fields,
  .result-meta > span:nth-child(2) {
    display: none;
  }

  .results-heading > div {
    display: block;
  }

  .results-label {
    display: none;
  }

  .query-label {
    max-width: 38%;
  }
}

@media (max-width: 420px) {
  .page-search {
    gap: 7px;
  }

  .search-submit {
    min-width: 66px;
  }

  .result-card {
    grid-template-columns: 1fr;
  }

  .result-cover {
    display: none;
  }
}
</style>
