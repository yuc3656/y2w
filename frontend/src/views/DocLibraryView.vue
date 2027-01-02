<template>
  <div class="doc-library-view" v-loading="loading">

    <header class="river-hero library-hero">
      <div class="gold-dust" aria-hidden="true">
        <i v-for="i in 18" :key="i" :style="{ left: (i * 31 % 97) + '%', top: (i * 47 % 83) + '%', animationDelay: -i * 1.5 + 's' }"></i>
      </div>
      <div class="river-copy"><p class="chapter">阅读与收藏</p><h1>文集</h1></div>
    </header>
    <section class="library-main-card anim-fade-up">
      <header class="library-tools">
        <nav class="ink-tabs" aria-label="文集范围">
          <button v-for="(label,key) in {my:'我的文档库', shared:'共享文档库'}" :key="key"
            class="mode-btn" :aria-pressed="activeTab === key" @click="selectTab(key)">{{ label }}</button>
        </nav>
        <button v-if="libraries.some(item => item.cover_path)" class="quiet-action covers-toggle"
          :aria-pressed="originalCovers" :title="originalCovers ? '切换书封' : '查看原封面'"
          @click="originalCovers = !originalCovers">
          <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true">
            <rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/>
            <path d="M4 19l6-5 3 2 4-5 4 4"/>
          </svg>
          {{ originalCovers ? '书封' : '原图' }}
        </button>
            <el-button v-if="activeTab === 'my'" size="small" class="create-btn" @click="openCreate">
              <el-icon :size="14"><Plus /></el-icon>创建文档库
            </el-button>
            <el-dropdown v-if="activeTab === 'shared'" @command="sortBy = $event; loadData()">
              <el-button size="small" class="sort-btn">{{ {created:'按时间', title:'按标题', doc_count:'按文档数'}[sortBy] || '排序' }} <el-icon><ArrowDown /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="created">按时间</el-dropdown-item>
                  <el-dropdown-item command="title">按标题</el-dropdown-item>
                  <el-dropdown-item command="doc_count">按文档数</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
      </header>

      <div v-if="libraries.length" class="library-grid">
        <div
          v-for="lib in libraries" :key="lib.id"
          :class="['library-card', { 'library-card--deleted': lib.deleted }]"
          role="link" tabindex="0" @keydown.enter.self="goLibrary(lib)" @click="goLibrary(lib)"
        >
          <BookBinding v-if="!originalCovers" :book-id="lib.id" />
          <div v-else class="card-cover">
            <img v-if="lib.cover_path" :src="lib.cover_path" class="cover-img" alt="" loading="lazy" />
            <span v-else class="cover-default"></span>
          </div>
          <div class="card-body">
            <div class="volume-credit">
              <span>{{ lib.doc_count || 0 }} 篇文档</span>
              <span v-if="activeTab === 'my' && !lib.deleted" class="access-label">{{ lib.is_public ? '公开' : '私有' }}</span>
            </div>
            <h2 class="card-title" :title="lib.title">{{ lib.title }}</h2>
            <p v-if="lib.description && lib.description !== lib.title" class="card-desc">{{ lib.description }}</p>
            <footer>
              <span class="card-owner">{{ lib.owner_name }}</span>
            <div v-if="activeTab === 'my' && !lib.deleted" class="card-actions">
              <el-button size="small" class="action-btn" @click="openEdit(lib, $event)" title="编辑">
                <el-icon :size="14"><Edit /></el-icon>
              </el-button>
              <el-popconfirm title="确定删除此文档库？" @confirm="handleDelete(lib.id)" @click.stop>
                <template #reference>
                  <el-button size="small" class="action-btn action-btn-delete" @click.stop title="删除">
                    <el-icon :size="14"><Delete /></el-icon>
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
            <div v-if="activeTab === 'shared' && !lib.deleted" class="card-actions">
              <el-button size="small" class="action-btn action-btn-share" @click="handleShare(lib, $event)" title="分享">
                <el-icon :size="14"><Promotion /></el-icon>
              </el-button>
            </div>
            </footer>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="empty-state">
        <p>{{ activeTab === 'my' ? '还没有创建任何文档库' : '暂无可浏览的共享文档库' }}</p>
        <el-button v-if="activeTab === 'my'" type="primary" class="create-btn" @click="openCreate">
          创建第一个文档库
        </el-button>
      </div>

      <!-- 分页 -->
      <div class="pagination" v-if="total > pageSize">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" v-model:current-page="page" @current-change="loadData" />
      </div>
    </section>

    <!-- 创建/编辑弹窗 -->
    <el-dialog v-model="showFormDialog" :title="editingLib ? '编辑文档库' : '创建文档库'" width="520" class="doc-dialog" :show-close="false" :close-on-click-modal="false" :lock-scroll="false" @closed="resetForm">
      <el-form label-position="top" class="doc-form">
        <el-form-item label="封面" class="doc-form-item">
          <div class="cover-upload">
            <label class="cover-upload-label">
              <input type="file" accept="image/*" @change="onCoverChange" ref="coverInput" hidden />
              <div class="cover-preview" v-if="coverPreview">
                <img :src="coverPreview" class="cover-preview-img" />
              </div>
              <div class="cover-placeholder" v-else>
                <div class="cover-placeholder-inner">
                  <svg viewBox="0 0 32 32" class="cover-placeholder-icon" fill="none">
                    <rect x="4" y="2" width="24" height="28" rx="2" stroke="currentColor" stroke-width="1.5" fill="none" opacity="0.5"/>
                    <line x1="10" y1="10" x2="22" y2="10" stroke="currentColor" stroke-width="1.5" opacity="0.4"/>
                    <line x1="10" y1="15" x2="18" y2="15" stroke="currentColor" stroke-width="1.5" opacity="0.3"/>
                  </svg>
                  <span>上传封面（可选）</span>
                </div>
              </div>
            </label>
            <span v-if="coverPreview" class="cover-clear" @click="clearCover">清除</span>
          </div>
        </el-form-item>
        <el-form-item label="标题" class="doc-form-item">
          <el-input v-model="form.title" maxlength="64" placeholder="输入文档库名称" />
        </el-form-item>
        <el-form-item label="描述" class="doc-form-item">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="256" placeholder="简短介绍（选填）" class="doc-textarea" />
        </el-form-item>
        <el-form-item label="权限" class="doc-form-item doc-form-item--switch">
          <div class="switch-row">
            <el-switch v-model="form.is_public" inline-prompt active-text="公开" inactive-text="私有" />
            <span class="visibility-note">{{ form.is_public ? '保存后所有人都能阅读，包括未登录的访客。' : '仅自己和管理员可见。' }}</span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="doc-dialog-footer">
          <el-button class="action-btn action-btn-cancel" @click="showFormDialog = false">取消</el-button>
          <el-button class="action-btn action-btn-retry" @click="handleSubmit" :loading="submitting" :disabled="submitting">
            {{ submitting ? (editingLib ? '保存中...' : '创建中...') : (editingLib ? '保存' : '创建') }}
          </el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import BookBinding from '../components/BookBinding.vue'
import { ref, reactive, onMounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, Promotion, Plus, Edit, Delete } from '@element-plus/icons-vue'
import api from '../utils/api.js'
import { authState, requireLogin } from '../utils/auth.js'
import { showCaptcha } from '../utils/captcha.js'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const submitting = ref(false)
const libraries = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const sortBy = ref('created')
const activeTab = ref(authState.user ? 'my' : 'shared')
const originalCovers = ref(activeTab.value === 'my')
watch(activeTab, tab => { originalCovers.value = tab === 'my' })
const searchKeyword = ref('')
const searching = ref(false)
const showFormDialog = ref(false)
const editingLib = ref(null)
const coverInput = ref(null)
const coverFile = ref(null)
const coverPreview = ref('')

const tabs = [
  { key: 'my', label: '我的文档库' },
  { key: 'shared', label: '共享文档库' },
]

const form = reactive({ title: '', description: '', is_public: false })

function resetForm() {
  form.title = ''
  form.description = ''
  form.is_public = false
  coverFile.value = null
  coverPreview.value = ''
  editingLib.value = null
  if (coverInput.value) coverInput.value.value = ''
}

async function selectTab(tab) {
  if (tab === 'my' && !await requireLogin(router, '查看个人文档库')) return
  activeTab.value = tab
  page.value = 1
  await loadData()
}

async function openCreate() {
  if (!await requireLogin(router, '创建文档库')) return
  resetForm()
  showFormDialog.value = true
}

function openEdit(lib, e) {
  e.stopPropagation()
  editingLib.value = lib
  form.title = lib.title
  form.description = lib.description || ''
  form.is_public = lib.is_public
  coverPreview.value = lib.cover_path || ''
  coverFile.value = null
  showFormDialog.value = true
}

function onCoverChange(e) {
  const f = e.target.files[0]
  if (!f) return
  if (f.size > 20 * 1024 * 1024) { ElMessage.warning('封面大小不能超过20MB'); return }
  coverFile.value = f
  const r = new FileReader()
  r.onload = () => { coverPreview.value = r.result }
  r.readAsDataURL(f)
}

function clearCover() {
  coverFile.value = null
  coverPreview.value = ''
  if (coverInput.value) coverInput.value.value = ''
}

async function loadData({ fallbackToShared = false } = {}) {
  loading.value = true
  try {
    const path = activeTab.value === 'my' ? '/documents/libraries' : '/documents/libraries/shared'
    const data = await api.get(path, { params: { page: page.value, page_size: pageSize, sort_by: sortBy.value } })
    libraries.value = data.items || []
    total.value = data.total || 0
    if (fallbackToShared && activeTab.value === 'my' && total.value === 0) {
      activeTab.value = 'shared'
      page.value = 1
      await loadData()
    }
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
  } finally {
    loading.value = false
  }
}

async function doSearch() {
  if (!searchKeyword.value.trim()) { loadData(); return }
  searching.value = true
  try {
    const data = await api.get('/documents/libraries/search', { params: { keyword: searchKeyword.value, page: 1, page_size: pageSize } })
    if (data.items?.length) {
      libraries.value = data.items
      total.value = data.total || 0
    } else {
      ElMessage.info('未找到匹配的文档库，展示全部共享内容')
      activeTab.value = 'shared'
      loadData()
    }
  } catch (e) {
    ElMessage.error(e.message || '搜索失败')
  } finally {
    searching.value = false
  }
}

async function handleSubmit() {
  if (!form.title.trim()) { ElMessage.warning('请输入标题'); return }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  submitting.value = true
  try {
    const params = {
      title: form.title, description: form.description,
      is_public: form.is_public, captcha_verify_param: captchaParam,
    }
    const formData = new FormData()
    Object.entries(params).forEach(([k, v]) => formData.append(k, v))
    if (coverFile.value) {
      const ossKey = await uploadCoverToOSS(coverFile.value)
      if (ossKey) formData.append('oss_cover_key', ossKey)
      else formData.append('cover', coverFile.value)
    }

    if (editingLib.value) {
      const res = await api.put(`/documents/libraries/${editingLib.value.id}`, formData)
      ElMessage.success(res.message || '文档库已更新')
    } else {
      const res = await api.post('/documents/libraries', formData)
      ElMessage.success(res.message || '文档库已创建')
    }
    showFormDialog.value = false
    resetForm()
    loadData()
  } catch (e) {
    ElMessage.error(e.message || (editingLib.value ? '更新失败' : '创建失败'))
  } finally {
    submitting.value = false
  }
}

async function uploadCoverToOSS(file) {
  try {
    const { oss_upload_url, oss_key, local_fallback } = await api.post('/documents/cover/oss-upload-url',
      new URLSearchParams({ filename: file.name }), { timeout: 10000 })
    if (local_fallback) return null
    await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('PUT', oss_upload_url)
      xhr.setRequestHeader('Content-Type', 'application/octet-stream')
      xhr.onload = () => xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error('OSS上传失败'))
      xhr.onerror = () => reject(new Error('OSS上传失败'))
      xhr.send(file)
    })
    return oss_key
  } catch (e) {
    console.error('[Cover OSS] upload failed, fallback skipped:', e.message)
    throw new Error('封面上传失败: ' + (e.message || '网络错误'))
  }
}

async function handleDelete(libId) {
  try {
    await api.delete(`/documents/libraries/${libId}`)
    ElMessage.success('文档库已删除')
    loadData()
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

function goLibrary(lib) {
  if (lib.deleted) return
  router.push({ path: `/library/${lib.id}`, query: activeTab.value === 'shared' ? { tab: 'shared' } : {} })
}

function handleShare(lib, e) {
  e.stopPropagation()
  const url = `${window.location.origin}/library/${lib.id}?tab=shared`
  const text = `推荐一个优质文档库「${lib.title}」，内含${lib.doc_count || 0}篇精选文档，快来查看吧！\n${url}`
  navigator.clipboard.writeText(text).then(() => {
    ElMessage.success('推荐词已复制，快去分享吧')
  }).catch(() => {
    ElMessage.error('复制失败，请手动复制')
  })
}

onMounted(() => {
  if (route.query.tab === 'shared') activeTab.value = 'shared'
  const sq = route.query.search
  if (sq) { searchKeyword.value = sq; activeTab.value = 'shared'; doSearch() }
  else if (!authState.user) { activeTab.value = 'shared'; loadData() }
  else loadData({ fallbackToShared: activeTab.value === 'my' })
})

watch(() => route.query.search, (val) => {
  if (val) { searchKeyword.value = val; activeTab.value = 'shared'; doSearch() }
  else {
    searchKeyword.value = ''
    if (!authState.user) activeTab.value = 'shared'
    loadData()
  }
})
</script>

<style scoped>
.doc-library-view {
  margin: 0 auto;
}

.library-tools { display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid var(--line); flex-wrap:wrap }
.library-main-card { position:relative }
.library-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0 clamp(28px,4vw,65px) }
.library-card { display:flex; align-items:center; gap:22px; padding:27px 0; cursor:pointer; border-bottom:1px solid var(--line) }
.card-cover { width:35%; aspect-ratio:16/9; overflow:hidden; border-radius:10px; flex:none; background:var(--y2w-bg-3) }
.cover-img,.cover-default { display:block; width:100%; height:100%; object-fit:cover; transition:transform .45s }
.cover-default { background:url('/river-voice.webp') 85% center/cover }
.library-card:hover .cover-img,.library-card:hover .cover-default { transform:scale(1.05) }
.card-body { flex:1; min-width:0 }
.volume-credit,.card-body footer { display:flex; align-items:center; gap:12px; font-size:13px; color:var(--y2w-text-muted) }
.volume-credit { color:var(--brass) }
.access-label { color:var(--y2w-text-muted) }
.card-title { font:600 17px/1.55 var(--y2w-font); margin:6px 0; color:var(--y2w-text-h); overflow-wrap:anywhere; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden }
.library-card:hover .card-title { color:var(--y2w-green) }
.card-desc,.card-owner { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:13px; color:var(--y2w-text-muted) }
.card-actions { margin-left:auto; display:flex }
.card-actions :deep(.action-btn) { color:var(--y2w-green)!important; background:none!important; border:none!important; box-shadow:none!important; width:32px; height:32px; margin:0 }
.card-actions :deep(.action-btn:hover) { background:var(--y2w-green-muted)!important }
@media(max-width:880px) { .library-grid { grid-template-columns:1fr } .card-cover { max-width:220px } }
@media(max-width:640px) {
  .library-card { gap:14px; padding:18px 0 }
  .card-cover { width:38% }
  .card-title { font-size:15px }
  .card-desc { display:none }
  .library-tools .ink-tabs { gap:14px }
  .library-tools .mode-btn { font-size:14px }
}
/* 封面上传 */
.cover-upload { display: flex; flex-direction: column; gap: 6px; width: 65%; }
.cover-upload-label { cursor: pointer; display: block; width: 100%; }
.cover-preview { width: 100%; aspect-ratio: 16/9; border-radius: 6px; overflow: hidden; }
.cover-preview-img { width: 100%; height: 100%; object-fit: cover; }
.cover-placeholder {
  display: flex; align-items: center; justify-content: center;
  width: 100%; aspect-ratio: 16/9; border-radius: 6px;
  background: linear-gradient(135deg, var(--y2w-green-glow), var(--y2w-grad-dark-2));
  border: 1px dashed var(--y2w-border-stronger);
  transition: all 0.2s;
}
.cover-placeholder:hover { border-color: var(--y2w-green-border-strong); }
.cover-placeholder-inner {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  color: var(--y2w-green); opacity: 0.4; font-size: 13px;
}
.cover-placeholder-icon { width: 48px; height: 48px; }
.cover-clear { font-size: 11px; color: var(--y2w-danger); cursor: pointer; }
.cover-clear:hover { text-decoration: underline; }

.empty-state { text-align: center; color: var(--y2w-text-muted); min-height: 34vh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px; }
.pagination { display: flex; justify-content: center; margin-top: 24px; }

/* 弹窗表单 */
.doc-form { padding: 32px 0 0; }
.doc-form-item { margin-bottom: 24px; }
.doc-form-item--switch { margin-bottom: 4px; }
.switch-row { display: flex; align-items: center; gap: 4px; }
.doc-form-item--switch :deep(.el-switch__label) { color: var(--y2w-warning) !important; font-weight: 500; }
.doc-form-item--switch :deep(.el-switch__label.is-active) { color: var(--y2w-warning) !important; }

.doc-form-item :deep(.el-form-item__label) {
  font-size: 12px; font-weight: 500;
  color: var(--y2w-text-muted);
  margin-bottom: 8px; padding-bottom: 0; line-height: 1.4;
}
.doc-form-item :deep(.el-input__wrapper) {
  background: var(--y2w-bg-5) !important;
  border-color: var(--y2w-border-strong) !important;
  box-shadow: none !important;
}
.doc-form-item :deep(.el-input__wrapper:hover) {
  border-color: var(--y2w-border-strongest) !important;
}
.doc-form-item :deep(.el-input__wrapper.is-focus) {
  border-color: var(--y2w-green-border-strong) !important;
}
.doc-form-item :deep(.el-input__inner) {
  color: var(--y2w-text);
}

/* 描述 textarea 暗色 */
.doc-textarea :deep(textarea) {
  background: var(--y2w-bg-5) !important;
  color: var(--y2w-text) !important;
  border-color: var(--y2w-border-strong) !important;
  resize: none;
}
.doc-textarea :deep(textarea):hover {
  border-color: var(--y2w-border-strongest) !important;
}
.doc-textarea :deep(textarea):focus {
  border-color: var(--y2w-green-border-strong) !important;
}

.doc-dialog-footer {
  display: flex; justify-content: flex-end;
}

/* -- Mobile -- */
@media (max-width: 640px) {
  :deep(.doc-dialog) {
    width: 92vw !important;
    margin: 0 auto;
  }
  .doc-form { padding-top: 16px; }
  .doc-form-item { margin-bottom: 16px; }
  .cover-upload { width: 100%; }
}
.covers-toggle { margin-left:auto; margin-right:18px }
.library-card { position:relative; isolation:isolate; transition:background .25s }
.library-card::before { position:absolute; inset:6px -14px; z-index:-1; border-radius:16px; content:""; transition:background .3s }
.library-card:hover::before,.library-card:focus-visible::before { background:var(--paper-surface) }
.library-card .binding { --binding-width:93px }
.library-card .card-title { font-size:18px; font-weight:600; line-height:1.6; margin:8px 0 }
@media(max-width:640px) {
  .library-card .binding { --binding-width:70px }
  .library-card .card-title { font-size:15px; margin:4px 0 }
  .covers-toggle { font-size:12px; margin-right:8px; gap:4px }
  .covers-toggle svg { display:none }
  .library-tools .ink-tabs { gap:12px }
  .library-tools :deep(.el-button) { padding-inline:8px!important }
}
</style>

<!-- 非 scoped: el-dialog teleport 到 body 后 scoped 样式无法穿透 -->
<style>
.doc-dialog-footer .action-btn-retry:hover {
  background: var(--y2w-bg-6) !important;
  border-color: var(--y2w-border-strongest) !important;
  color: var(--y2w-text-h) !important;
}
.covers-toggle { margin-left:auto; margin-right:18px }
.library-card { position:relative; isolation:isolate; transition:background .25s }
.library-card::before { position:absolute; inset:6px -14px; z-index:-1; border-radius:16px; content:""; transition:background .3s }
.library-card:hover::before,.library-card:focus-visible::before { background:var(--paper-surface) }
.library-card .binding { --binding-width:93px }
.library-card .card-title { font-size:18px; font-weight:600; line-height:1.6; margin:8px 0 }
@media(max-width:640px) {
  .library-card .binding { --binding-width:70px }
  .library-card .card-title { font-size:15px; margin:4px 0 }
  .covers-toggle { font-size:12px; margin-right:8px; gap:4px }
  .covers-toggle svg { display:none }
  .library-tools .ink-tabs { gap:12px }
  .library-tools :deep(.el-button) { padding-inline:8px!important }
}
</style>
