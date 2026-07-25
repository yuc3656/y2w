<template>
  <div class="doc-library-view" v-loading="loading">

    <el-card class="library-main-card anim-fade-up" shadow="never">
      <template #header>
        <div class="card-header">
          <!-- Tab 滑块切换 -->
          <div class="mode-switch">
            <div class="mode-slider" :style="{ transform: activeTab === 'my' ? 'translateX(0)' : 'translateX(100%)' }"></div>
            <button
              class="mode-btn" :class="{ active: activeTab === 'my' }"
              @click="activeTab = 'my'; page = 1; loadData()"
            >我的文档库</button>
            <button
              class="mode-btn" :class="{ active: activeTab === 'shared' }"
              @click="activeTab = 'shared'; page = 1; loadData()"
            >共享文档库</button>
          </div>
          <!-- 右侧操作 -->
          <div class="header-actions">
            <el-button v-if="activeTab === 'my'" class="create-btn" @click="openCreate">
              <el-icon :size="16"><Plus /></el-icon>创建文档库
            </el-button>
            <el-dropdown v-if="activeTab === 'shared'" @command="sortBy = $event; loadData()">
              <el-button size="small" class="sort-btn">排序</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="created">按时间</el-dropdown-item>
                  <el-dropdown-item command="title">按标题</el-dropdown-item>
                  <el-dropdown-item command="doc_count">按文档数</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>
      </template>

    <!-- 卡片网格 -->
      <div v-if="libraries.length" class="library-grid">
        <div
          v-for="lib in libraries" :key="lib.id"
          :class="['library-card', { 'library-card--deleted': lib.deleted }]"
          @click="goLibrary(lib)"
        >
          <div class="card-cover">
            <img v-if="lib.cover_path" :src="lib.cover_path" class="cover-img" />
            <div v-else class="cover-default">
              <svg viewBox="0 0 32 32" width="32" height="32" fill="none">
                <rect x="4" y="2" width="24" height="28" rx="2" stroke="currentColor" stroke-width="1.5" fill="none" opacity="0.5"/>
                <line x1="10" y1="10" x2="22" y2="10" stroke="currentColor" stroke-width="1.5" opacity="0.4"/>
                <line x1="10" y1="15" x2="18" y2="15" stroke="currentColor" stroke-width="1.5" opacity="0.3"/>
              </svg>
            </div>
            <span v-if="lib.doc_count" class="card-count">{{ lib.doc_count }}篇</span>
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
          </div>
          <div class="card-body">
            <el-tooltip :content="lib.title" placement="top" :show-after="500" :disabled="lib.title.length <= 10">
              <p class="card-title">{{ lib.title }}</p>
            </el-tooltip>
            <div class="card-desc-row">
              <el-tooltip :content="lib.description || '暂无描述'" placement="top" :show-after="500" :disabled="!lib.description || lib.description.length <= 20">
                <span class="card-desc">{{ lib.description || '暂无描述' }}</span>
              </el-tooltip>
              <el-tooltip v-if="lib.owner_name" :content="lib.owner_name" placement="top" :show-after="500" :disabled="lib.owner_name.length <= 6">
                <span class="card-owner">{{ lib.owner_name }}</span>
              </el-tooltip>
            </div>
          </div>
          <div v-if="lib.deleted" class="card-deleted-overlay">
            <span>已删除</span>
          </div>
          <div v-if="lib.review_status === 'rejected' && !lib.deleted" class="card-review-tag rejected">审核未通过</div>
          <div v-if="lib.review_status === 'pending' && !lib.deleted" class="card-review-tag pending">审核中</div>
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
    </el-card>

    <!-- 创建/编辑弹窗 -->
    <el-dialog v-model="showFormDialog" :title="editingLib ? '编辑文档库' : '创建文档库'" width="520" class="doc-dialog" :show-close="false" :close-on-click-modal="false" :lock-scroll="false" @closed="resetForm">
      <!-- AI审核蒙版 -->
      <div v-if="submitting && form.is_public" class="review-overlay">
        <div class="review-overlay-content">
          <svg class="review-vortex" viewBox="0 0 32 32" width="40" height="40">
            <defs><path id="rp" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
            <g transform="rotate(-20,16,16)">
              <use href="#rp" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)"/>
              <use href="#rp" fill="#555" opacity="0.55" transform="rotate(300,16,16)"/>
              <use href="#rp" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)"/>
              <use href="#rp" fill="#444" opacity="0.35" transform="rotate(120,16,16)"/>
            </g>
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9"/>
          </svg>
          <p class="review-overlay-text">AI审核中，请稍候...</p>
        </div>
      </div>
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
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="doc-dialog-footer">
          <el-button class="cancel-btn" @click="showFormDialog = false">取消</el-button>
          <el-button type="primary" class="create-btn" @click="handleSubmit" :loading="submitting" :disabled="submitting">
            <template v-if="submitting && form.is_public">AI审核中，请稍候...</template>
            <template v-else>{{ submitting ? (editingLib ? '保存中...' : '创建中...') : (editingLib ? '保存' : '创建') }}</template>
          </el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search, Promotion } from '@element-plus/icons-vue'
import api from '../utils/api.js'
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
const activeTab = ref('my')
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

function openCreate() {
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

async function loadData() {
  loading.value = true
  try {
    const path = activeTab.value === 'my' ? '/documents/libraries' : '/documents/libraries/shared'
    const data = await api.get(path, { params: { page: page.value, page_size: pageSize, sort_by: sortBy.value } })
    libraries.value = data.items || []
    total.value = data.total || 0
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
    }

    if (editingLib.value) {
      const res = await api.put(`/documents/libraries/${editingLib.value.id}`, formData)
      ElMessage.success(res.message || '文档库已更新')
    } else {
      const res = await api.post('/documents/libraries', formData)
      if (res.review_pending) {
        ElMessage.info('AI审核中，审核通过后将公开可见')
      } else {
        ElMessage.success(res.message || '文档库已创建')
      }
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
    const { oss_upload_url, oss_key } = await api.post('/documents/cover/oss-upload-url',
      new URLSearchParams({ filename: file.name }), { timeout: 10000 })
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
  else loadData()
})

watch(() => route.query.search, (val) => {
  if (val) { searchKeyword.value = val; activeTab.value = 'shared'; doSearch() }
  else { searchKeyword.value = ''; loadData() }
})
</script>

<style scoped>
.doc-library-view {
  margin: 0 auto;
}

/* -- 主卡片 -- */
.library-main-card { margin-top: 4px; min-height: 95vh; }
.library-main-card :deep(.el-card__body) { padding: 0 16px 16px; }

/* -- Card Header -- */
.card-header {
  display: flex; align-items: center; gap: 8px;
  font-size: 14px; font-weight: 600; color: var(--y2w-text-h); letter-spacing: 0.02em;
}
.card-header-icon {
  width: 22px; height: 22px;
  display: flex; align-items: center; justify-content: center; color: var(--y2w-green);
}

/* -- 滑块切换 -- */
.mode-switch {
  position: relative; display: inline-flex; gap: 0;
  background: rgba(255,255,255,0.04);
  padding: 3px; border-radius: var(--y2w-r-sm); margin-left: 12px;
}
.mode-slider {
  position: absolute; top: 3px; left: 3px;
  width: calc(50% - 3px); height: calc(100% - 6px);
  background: rgba(255,255,255,0.08);
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: 6px;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.12),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    0 1px 4px rgba(0,0,0,0.15);
  transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 0; pointer-events: none;
}
.mode-btn {
  position: relative; z-index: 1;
  display: inline-flex; align-items: center; gap: 4px;
  padding: 4px 12px; font-size: 12px; font-weight: 500;
  font-family: var(--y2w-font); color: var(--y2w-text-muted);
  background: transparent; border: none; border-radius: 6px;
  cursor: pointer; transition: color 0.25s var(--y2w-ease); line-height: 1.4;
}
.mode-btn:hover { color: var(--y2w-text); }
.mode-btn.active { color: var(--y2w-text-h); }

/* -- 右侧操作 -- */
.header-actions { margin-left: auto; display: flex; align-items: center; gap: 8px; }

.create-btn {
  background: rgba(255,255,255,0.06) !important;
  border: 1px solid rgba(255,255,255,0.10) !important;
  color: #d9d9d6 !important; font-weight: 600;
  border-radius: var(--y2w-r-sm) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.10),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    inset 1px 0 0 rgba(255,255,255,0.04),
    inset -1px 0 0 rgba(255,255,255,0.04),
    0 1px 3px rgba(0,0,0,0.15) !important;
}
.el-button.create-btn:hover {
  background: rgba(255,255,255,0.10) !important;
  border-color: rgba(255,255,255,0.16) !important;
  color: #fff !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.14),
    inset 0 -1px 0 rgba(255,255,255,0.06),
    inset 1px 0 0 rgba(255,255,255,0.06),
    inset -1px 0 0 rgba(255,255,255,0.06),
    0 2px 6px rgba(0,0,0,0.2) !important;
}

.sort-btn {
  background: rgba(255,255,255,0.06) !important; border-color: rgba(255,255,255,0.1) !important;
  color: var(--y2w-text-muted) !important;
}

.search-bar { display: flex; gap: 8px; margin-bottom: 16px; align-items: center; }
.search-input { flex: 1; }
.search-btn { flex-shrink: 0; }

.library-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}
@media (max-width: 1000px) { .library-grid { grid-template-columns: repeat(3, 1fr); } }
@media (max-width: 680px) { .library-grid { grid-template-columns: repeat(2, 1fr); } }

.library-card {
  cursor: pointer;
  overflow: hidden;
  border: 1px solid rgba(255,255,255,0.06);
  border-radius: 8px;
  background: rgba(255,255,255,0.03);
  transition: transform 0.2s, box-shadow 0.2s;
}
.library-card:hover {
  border-color: rgba(42,219,92,0.25);
  box-shadow: 0 0 20px rgba(42,219,92,0.06);
  transform: translateY(-2px);
}
.library-card--deleted { cursor: default; opacity: 0.5; filter: grayscale(0.6); }
.library-card--deleted:hover { transform: none; box-shadow: none; }

.card-cover {
  position: relative; aspect-ratio: 16/9; overflow: hidden;
  background: linear-gradient(135deg, rgba(42,219,92,0.06) 0%, rgba(0,0,0,0.15) 100%);
  border-radius: 8px 8px 0 0;
}
.cover-img { width: 100%; height: 100%; object-fit: cover; }
.cover-default {
  display: flex; align-items: center; justify-content: center;
  width: 100%; height: 100%; color: var(--y2w-green); opacity: 0.3;
}
.card-count {
  position: absolute; bottom: 6px; right: 8px;
  font-size: 11px; color: rgba(255,255,255,0.7);
  background: rgba(0,0,0,0.5); padding: 1px 8px; border-radius: 8px;
}

.card-body { padding: 8px 8px 8px; border-top: 1px solid rgba(255,255,255,0.04); }
.card-title { font-size: 13px; font-weight: 600; color: var(--y2w-text-primary); font-family: var(--y2w-font); line-height: 1.3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card-desc-row { display: flex; align-items: baseline; gap: 6px; margin-top: 1px; }
.card-desc { font-size: 11px; color: var(--y2w-text-muted); line-height: 1.3; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; min-width: 0; }
.card-owner { font-size: 10px; color: rgba(255,255,255,0.3); white-space: nowrap; flex-shrink: 0; max-width: 80px; overflow: hidden; text-overflow: ellipsis; }

.card-deleted-overlay {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  background: rgba(0,0,0,0.5); color: rgba(255,255,255,0.5); font-size: 14px; font-weight: 600;
}
.card-review-tag {
  position: absolute; top: 6px; left: 6px; font-size: 10px; padding: 1px 8px; border-radius: 8px;
  background: rgba(0,0,0,0.55); color: rgba(255,255,255,0.7);
}
.card-review-tag.rejected { color: #f56c6c; }
.card-review-tag.pending { color: #e6a23c; }

.card-actions {
  position: absolute; top: 6px; right: 6px;
  display: flex; gap: 1px; opacity: 0;
  transition: opacity 0.2s;
}
.library-card:hover .card-actions { opacity: 1; }
.card-actions .action-btn { min-width: 24px !important; height: 24px !important; padding: 0 !important; font-size: 12px !important; }
.card-actions .action-btn + .action-btn { margin-left: 1.5px !important; }
.card-actions .action-btn-delete:hover { color: var(--y2w-text-muted) !important; }
.card-actions .action-btn-share:hover {
  background: rgba(20,80,35,0.2) !important;
  border-color: rgba(20,80,35,0.4) !important;
  color: var(--y2w-text-muted) !important;
}

/* 封面上传 */
.cover-upload { display: flex; flex-direction: column; gap: 6px; width: 65%; }
.cover-upload-label { cursor: pointer; display: block; width: 100%; }
.cover-preview { width: 100%; aspect-ratio: 16/9; border-radius: 6px; overflow: hidden; }
.cover-preview-img { width: 100%; height: 100%; object-fit: cover; }
.cover-placeholder {
  display: flex; align-items: center; justify-content: center;
  width: 100%; aspect-ratio: 16/9; border-radius: 6px;
  background: linear-gradient(135deg, rgba(42,219,92,0.06), rgba(0,0,0,0.3));
  border: 1px dashed rgba(255,255,255,0.12);
  transition: all 0.2s;
}
.cover-placeholder:hover { border-color: rgba(42,219,92,0.3); }
.cover-placeholder-inner {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  color: var(--y2w-green); opacity: 0.4; font-size: 13px;
}
.cover-placeholder-icon { width: 48px; height: 48px; }
.cover-clear { font-size: 11px; color: #f56c6c; cursor: pointer; }
.cover-clear:hover { text-decoration: underline; }

.empty-state { text-align: center; color: var(--y2w-text-muted); min-height: 60vh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px; }
.pagination { display: flex; justify-content: center; margin-top: 24px; }

/* AI审核蒙版 */
.review-overlay {
  position: absolute; inset: 0; z-index: 10;
  background: rgba(0,0,0,0.7);
  display: flex; align-items: center; justify-content: center;
  border-radius: 12px;
}
.review-overlay-content { text-align: center; }
.review-vortex { animation: review-spin 2s linear infinite; margin-bottom: 12px; }
.review-overlay-text { font-size: 14px; font-weight: 600; color: var(--y2w-green); font-family: var(--y2w-font); }
@keyframes review-spin { from { transform: rotate(0deg) } to { transform: rotate(360deg) } }

/* 弹窗表单 */
.doc-form { padding: 32px 0 0; }
.doc-form-item { margin-bottom: 24px; }
.doc-form-item--switch { margin-bottom: 4px; }
.switch-row { display: flex; align-items: center; gap: 4px; }
.doc-form-item--switch :deep(.el-switch__label) { color: #e6a23c !important; font-weight: 500; }
.doc-form-item--switch :deep(.el-switch__label.is-active) { color: #e6a23c !important; }

.doc-form-item :deep(.el-form-item__label) {
  font-size: 12px; font-weight: 500;
  color: var(--y2w-text-muted);
  margin-bottom: 8px; padding-bottom: 0; line-height: 1.4;
}
.doc-form-item :deep(.el-input__wrapper) {
  background: rgba(255,255,255,0.06) !important;
  border-color: rgba(255,255,255,0.1) !important;
  box-shadow: none !important;
}
.doc-form-item :deep(.el-input__wrapper:hover) {
  border-color: rgba(255,255,255,0.18) !important;
}
.doc-form-item :deep(.el-input__wrapper.is-focus) {
  border-color: rgba(42,219,92,0.35) !important;
}
.doc-form-item :deep(.el-input__inner) {
  color: var(--y2w-text-primary);
}

/* 描述 textarea 暗色 */
.doc-textarea :deep(textarea) {
  background: rgba(255,255,255,0.06) !important;
  color: var(--y2w-text-primary) !important;
  border-color: rgba(255,255,255,0.1) !important;
  resize: none;
}
.doc-textarea :deep(textarea):hover {
  border-color: rgba(255,255,255,0.18) !important;
}
.doc-textarea :deep(textarea):focus {
  border-color: rgba(42,219,92,0.35) !important;
}

.doc-dialog-footer {
  display: flex; justify-content: flex-end;
}
.doc-dialog-footer .cancel-btn {
  margin-right: -1px !important;
  background: rgba(255,255,255,0.06) !important;
  border: 1px solid rgba(255,255,255,0.10) !important;
  border-radius: var(--y2w-r-sm) !important;
  color: var(--y2w-text-muted) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.10),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    inset 1px 0 0 rgba(255,255,255,0.04),
    inset -1px 0 0 rgba(255,255,255,0.04),
    0 1px 3px rgba(0,0,0,0.15) !important;
}
.doc-dialog-footer .cancel-btn:hover {
  background: rgba(245,108,108,0.1) !important;
  border-color: rgba(245,108,108,0.25) !important;
  color: var(--y2w-text-muted) !important;
}
.doc-dialog-footer .cancel-btn:focus-visible {
  background: rgba(245,108,108,0.1) !important;
  border-color: rgba(245,108,108,0.25) !important;
  color: var(--y2w-text-muted) !important;
}
.doc-dialog-footer .create-btn {
  background: rgba(255,255,255,0.06) !important;
  border-color: rgba(255,255,255,0.10) !important;
  color: var(--y2w-text-muted) !important; font-weight: 600;
  border-radius: var(--y2w-r-sm) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.10),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    inset 1px 0 0 rgba(255,255,255,0.04),
    inset -1px 0 0 rgba(255,255,255,0.04),
    0 1px 3px rgba(0,0,0,0.15) !important;
}
.el-button.doc-dialog-footer .create-btn:hover {
  background: rgba(255,255,255,0.10) !important;
  border-color: rgba(255,255,255,0.16) !important;
  color: #fff !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.14),
    inset 0 -1px 0 rgba(255,255,255,0.06),
    inset 1px 0 0 rgba(255,255,255,0.06),
    inset -1px 0 0 rgba(255,255,255,0.06),
    0 2px 6px rgba(0,0,0,0.2) !important;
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
</style>
