<template>
  <div class="doc-detail-view" v-loading="loading">
    <el-page-header @back="$router.push($route.query.tab === 'shared' ? '/library?tab=shared' : '/library')" class="anim-fade-up clean-back">
      <template #icon><el-icon><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg></el-icon></template>
      <template #content>
        <span class="page-title">{{ library.title }}</span>
      </template>
    </el-page-header>

    <!-- 删除状态的提示 -->
    <div v-if="deleted" class="deleted-banner anim-fade-up-d1">
      <p>该文档库已被作者删除</p>
    </div>

    <template v-if="!deleted">
      <!-- 工具栏 -->
      <div class="toolbar anim-fade-up-d1">
        <el-button v-if="isOwner" class="add-btn" @click="openAddDialog">
          <el-icon :size="16"><Plus /></el-icon>添加文档
        </el-button>
        <div class="toolbar-spacer"></div>
        <el-dropdown v-if="isOwner" @command="sortBy = $event; loadItems()">
          <el-button size="small" class="sort-btn">排序</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="created">按时间</el-dropdown-item>
              <el-dropdown-item command="title">按标题</el-dropdown-item>
              <el-dropdown-item command="custom">自定义</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>

      <!-- 文档列表 -->
      <div v-if="items.length" class="item-list anim-fade-up-d2">
        <div v-for="it in items" :key="it.id" class="item-row">
          <div class="item-cover">
            <img v-if="it.cover_path" :src="it.cover_path" class="item-cover-img" />
            <div v-else class="item-cover-default">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3">
                <path d="M4 19.5A2.5 2.5 0 016.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z"/>
              </svg>
            </div>
          </div>
          <div class="item-body" @click="goTask(it.task_id)">
            <p class="item-title">
              <span v-if="it.asr_model === 'sensevoice'" class="asr-tag asr-y2w">Y2W</span>
              <span v-else-if="it.asr_model" class="asr-tag asr-doubao">豆包</span>
              {{ it.title }}
            </p>
            <p class="item-desc" v-if="it.description">{{ it.description }}</p>
            <p class="item-meta">{{ it.created_at?.slice(0, 10) }}</p>
          </div>
          <div v-if="isOwner" class="item-actions">
            <el-dropdown trigger="click" @command="(cmd) => handlePinCmd(it, cmd)">
              <el-button size="small" :class="['action-btn', { 'action-btn--active': it.is_pinned }]" title="置顶">
                <svg v-if="it.is_pinned" viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M16 12V4h1V2H7v2h1v8l-2 2v2h5.2v6h1.6v-6H18v-2l-2-2z"/></svg>
                <el-icon v-else :size="14"><Top /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="pin">置顶</el-dropdown-item>
                  <el-dropdown-item v-if="it.is_pinned" command="unpin">取消置顶</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button size="small" class="action-btn" @click="openItemEdit(it)" title="编辑">
              <el-icon :size="14"><Edit /></el-icon>
            </el-button>
            <el-popconfirm title="确定移除此文档？" @confirm="handleDelete(it.id)">
              <template #reference>
                <el-button size="small" class="action-btn action-btn-delete">
                  <el-icon :size="14"><Delete /></el-icon>
                </el-button>
              </template>
            </el-popconfirm>
          </div>
        </div>
      </div>

      <div v-else-if="!loading" class="empty-state anim-fade-up-d2">
        <p>{{ isOwner ? '还没有添加任何文档，点击上方按钮添加' : '该文档库暂无文档' }}</p>
      </div>

      <div class="pagination" v-if="total > pageSize">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" v-model:current-page="page" @current-change="loadItems" />
      </div>
    </template>

    <!-- 添加文档弹窗 -->
    <el-dialog v-model="showAddDialog" title="添加文档" width="800" top="8vh" class="doc-dialog" :show-close="false" :close-on-click-modal="false" :lock-scroll="false">
      <!-- 提交等待蒙版 -->
      <div v-if="adding" class="review-overlay">
        <div class="review-overlay-content">
          <svg class="review-vortex" viewBox="0 0 32 32" width="40" height="40">
            <defs><path id="rp2" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
            <g transform="rotate(-20,16,16)">
              <use href="#rp2" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)"/>
              <use href="#rp2" fill="#555" opacity="0.55" transform="rotate(300,16,16)"/>
              <use href="#rp2" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)"/>
              <use href="#rp2" fill="#444" opacity="0.35" transform="rotate(120,16,16)"/>
            </g>
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9"/>
          </svg>
          <p class="review-overlay-text">处理中，请稍候...</p>
        </div>
      </div>
      <div class="add-step" v-if="!selectedTask">
        <!-- 筛选栏 -->
        <div class="filter-panel">
          <div class="filter-row">
            <el-date-picker v-model="filterDateFrom" type="date" placeholder="开始日期" class="filter-date" value-format="YYYY-MM-DD" popper-class="y2w-date-popper" />
            <el-date-picker v-model="filterDateTo" type="date" placeholder="结束日期" class="filter-date" value-format="YYYY-MM-DD" popper-class="y2w-date-popper" />
            <el-input v-model="filterKeyword" placeholder="搜索智能标题 / 原生标题" clearable class="filter-input" :prefix-icon="Search" />
            <el-button type="primary" class="filter-btn" @click="searchTasks" :loading="searching">搜索</el-button>
          </div>
        </div>
        <div class="task-list" v-loading="searching">
          <div
            v-for="t in taskResults" :key="t.task_id"
            class="task-item"
            @click="selectedTask = t"
          >
            <div class="task-item-main">
              <p class="task-title">
                <span v-if="t.asr_model === 'sensevoice'" class="asr-tag asr-y2w">Y2W</span>
                <span v-else-if="t.asr_model" class="asr-tag asr-doubao">豆包</span>
                {{ t.smart_title || t.original_filename }}
              </p>
              <p class="task-meta">{{ t.original_filename }} · {{ (t.duration/60).toFixed(1) }}分钟 · {{ t.created_at?.slice(0,10) }}</p>
            </div>
            <el-icon class="task-item-arrow" :size="16"><ArrowRight /></el-icon>
          </div>
          <p v-if="!searching && taskResults.length === 0" class="task-empty">暂无匹配的转写任务</p>
        </div>
      </div>
      <div class="add-step" v-else>
        <div class="sel-task-card">
          <p class="sel-task-title">{{ selectedTask.smart_title || selectedTask.original_filename }}</p>
          <p class="sel-task-meta">{{ selectedTask.original_filename }} · {{ (selectedTask.duration/60).toFixed(1) }}分钟 · {{ selectedTask.created_at?.slice(0,10) }}</p>
        </div>
        <el-form label-position="top">
          <el-form-item label="封面" class="doc-form-item">
            <div class="cover-upload">
              <label class="cover-upload-label">
                <input type="file" accept="image/*" @change="onItemCoverChange" ref="itemCoverInput" hidden />
                <div class="cover-preview item-cover-pv" v-if="itemCoverPreview">
                  <img :src="itemCoverPreview" class="cover-preview-img" />
                </div>
                <div class="cover-placeholder item-cover-ph" v-else>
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
              <span v-if="itemCoverPreview" class="cover-clear" @click="clearItemCover">清除</span>
            </div>
          </el-form-item>
          <el-form-item label="设置标题">
            <el-radio-group v-model="addForm.title_type">
              <el-radio value="smart">智能标题</el-radio>
              <el-radio value="original">原生标题</el-radio>
              <el-radio value="custom">自定义</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="addForm.title_type !== 'custom'" class="doc-form-item">
            <el-input :model-value="previewTitle" disabled />
          </el-form-item>
          <el-form-item v-if="addForm.title_type === 'custom'" class="doc-form-item">
            <el-input v-model="addForm.custom_title" maxlength="128" placeholder="输入自定义标题" />
          </el-form-item>
          <el-form-item label="描述">
            <el-input v-model="addForm.description" type="textarea" :rows="2" maxlength="256" placeholder="选填" />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button v-if="selectedTask" class="action-btn action-btn-cancel" @click="selectedTask = null">上一步</el-button>
        <el-button class="action-btn action-btn-cancel" @click="showAddDialog = false">取消</el-button>
        <el-button v-if="selectedTask" class="action-btn action-btn-retry" @click="handleAdd" :loading="adding">添加</el-button>
      </template>
    </el-dialog>

    <!-- 编辑文档弹窗 -->
    <el-dialog v-model="showEditDialog" title="编辑文档" width="520" top="8vh" class="doc-dialog" :show-close="false" :close-on-click-modal="false" :lock-scroll="false" @closed="resetItemEdit">
      <div v-if="editing" class="review-overlay">
        <div class="review-overlay-content">
          <svg class="review-vortex" viewBox="0 0 32 32" width="40" height="40">
            <defs><path id="rp3" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16"/></defs>
            <g transform="rotate(-20,16,16)">
              <use href="#rp3" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)"/>
              <use href="#rp3" fill="#555" opacity="0.55" transform="rotate(300,16,16)"/>
              <use href="#rp3" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)"/>
              <use href="#rp3" fill="#444" opacity="0.35" transform="rotate(120,16,16)"/>
            </g>
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9"/>
          </svg>
          <p class="review-overlay-text">处理中，请稍候...</p>
        </div>
      </div>
      <el-form label-position="top" class="doc-form">
        <el-form-item label="封面" class="doc-form-item">
          <div class="cover-upload">
            <label class="cover-upload-label">
              <input type="file" accept="image/*" @change="onEditCoverChange" ref="editCoverInput" hidden />
              <div class="cover-preview item-cover-pv" v-if="editCoverPreview">
                <img :src="editCoverPreview" class="cover-preview-img" />
              </div>
              <div class="cover-placeholder item-cover-ph" v-else>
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
            <span v-if="editCoverPreview" class="cover-clear" @click="clearEditCover">清除</span>
          </div>
        </el-form-item>
        <el-form-item label="设置标题">
          <el-radio-group v-model="editForm.title_type">
            <el-radio value="smart">智能标题</el-radio>
            <el-radio value="original">原生标题</el-radio>
            <el-radio value="custom">自定义</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="editForm.title_type !== 'custom'" class="doc-form-item">
          <el-input :model-value="editPreviewTitle" disabled />
        </el-form-item>
        <el-form-item v-if="editForm.title_type === 'custom'" class="doc-form-item">
          <el-input v-model="editForm.custom_title" maxlength="128" placeholder="输入自定义标题" />
        </el-form-item>
        <el-form-item label="描述" class="doc-form-item">
          <el-input v-model="editForm.description" type="textarea" :rows="2" maxlength="256" placeholder="选填" />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="doc-dialog-footer">
          <el-button class="action-btn action-btn-cancel" @click="showEditDialog = false">取消</el-button>
          <el-button class="action-btn action-btn-retry" @click="handleItemEdit" :loading="editing">保存</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, computed, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search, ArrowRight, Edit } from '@element-plus/icons-vue'
import api from '../utils/api.js'
import { authState } from '../utils/auth.js'
import { showCaptcha } from '../utils/captcha.js'

const route = useRoute()
const router = useRouter()
const libId = route.params.id

const loading = ref(false)
const adding = ref(false)
const searching = ref(false)
const deleted = ref(false)
const library = ref({})
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 50
const sortBy = ref('title')
const showAddDialog = ref(false)
const selectedTask = ref(null)
const filterKeyword = ref('')
const filterDateFrom = ref('')
const filterDateTo = ref('')
const taskResults = ref([])
const hoverTask = ref('')

const isOwner = computed(() => authState.user && library.value.user_no === authState.user.user_no)

const itemCoverFile = ref(null)
const itemCoverPreview = ref('')
const itemCoverInput = ref(null)

const addForm = reactive({ title_type: 'smart', custom_title: '', description: '' })
const showEditDialog = ref(false)
const editing = ref(false)
const editTarget = ref(null)
const editForm = reactive({ title_type: 'smart', custom_title: '', description: '' })
const editCoverFile = ref(null)
const editCoverPreview = ref('')
const editCoverInput = ref(null)

const editPreviewTitle = computed(() => {
  if (!editTarget.value) return ''
  if (editForm.title_type === 'smart') return editTarget.value.title
  if (editForm.title_type === 'original') return editTarget.value.title
  return ''
})

function onEditCoverChange(e) {
  const f = e.target.files[0]
  if (!f) return
  if (f.size > 20 * 1024 * 1024) { ElMessage.warning('封面大小不能超过20MB'); return }
  editCoverFile.value = f
  const r = new FileReader()
  r.onload = () => { editCoverPreview.value = r.result }
  r.readAsDataURL(f)
}
function clearEditCover() {
  editCoverFile.value = null
  editCoverPreview.value = ''
  if (editCoverInput.value) editCoverInput.value.value = ''
}

function openItemEdit(it) {
  editTarget.value = it
  editForm.title_type = it.title_type || 'smart'
  editForm.custom_title = it.title_type === 'custom' ? it.title : ''
  editForm.description = it.description || ''
  editCoverFile.value = null
  editCoverPreview.value = it.cover_path || ''
  showEditDialog.value = true
}
function resetItemEdit() {
  editTarget.value = null
  editCoverFile.value = null
  editCoverPreview.value = ''
}

async function handleItemEdit() {
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  editing.value = true
  try {
    const formData = new FormData()
    formData.append('title_type', editForm.title_type)
    formData.append('custom_title', editForm.custom_title)
    formData.append('description', editForm.description)
    formData.append('captcha_verify_param', captchaParam)
    if (editCoverFile.value) {
      const ossKey = await uploadCoverToOSS(editCoverFile.value)
      if (ossKey) formData.append('oss_cover_key', ossKey)
    }

    await api.put(`/documents/items/${editTarget.value.id}`, formData)
    ElMessage.success('文档已更新')
    showEditDialog.value = false
    resetItemEdit()
    loadItems()
  } catch (e) {
    ElMessage.error(e.message || '编辑失败')
  } finally {
    editing.value = false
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
    console.error('[Cover OSS] upload failed:', e.message)
    throw new Error('封面上传失败: ' + (e.message || '网络错误'))
  }
}
const previewTitle = computed(() => {
  if (!selectedTask.value) return ''
  if (addForm.title_type === 'smart') return selectedTask.value.smart_title || ''
  if (addForm.title_type === 'original') return selectedTask.value.original_filename || ''
  return ''
})

async function loadLibrary() {
  loading.value = true
  try {
    const data = await api.get(`/documents/libraries/${libId}`)
    if (data.deleted) {
      deleted.value = true
      library.value = data
      return
    }
    library.value = data
    await loadItems()
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
    router.push('/library')
  } finally {
    loading.value = false
  }
}

async function loadItems() {
  try {
    const data = await api.get(`/documents/libraries/${libId}/items`, {
      params: { page: page.value, page_size: pageSize, sort_by: sortBy.value }
    })
    library.value = data.library
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
  }
}

async function searchTasks() {
  searching.value = true
  try {
    const params = { page: 1, page_size: 20 }
    if (filterKeyword.value) params.keyword = filterKeyword.value
    if (filterDateFrom.value) params.date_from = filterDateFrom.value
    if (filterDateTo.value) params.date_to = filterDateTo.value
    const data = await api.get('/documents/tasks/search', { params })
    taskResults.value = data.items || []
  } catch (e) { /* ignore */ } finally { searching.value = false }
}

function onItemCoverChange(e) {
  const f = e.target.files[0]
  if (!f) return
  if (f.size > 20 * 1024 * 1024) { ElMessage.warning('封面大小不能超过20MB'); return }
  itemCoverFile.value = f
  const r = new FileReader()
  r.onload = () => { itemCoverPreview.value = r.result }
  r.readAsDataURL(f)
}
function clearItemCover() {
  itemCoverFile.value = null
  itemCoverPreview.value = ''
  if (itemCoverInput.value) itemCoverInput.value.value = ''
}

async function openAddDialog() {
  selectedTask.value = null
  filterKeyword.value = ''
  filterDateFrom.value = ''
  filterDateTo.value = ''
  clearItemCover()
  showAddDialog.value = true
  await searchTasks()
}

async function handleAdd() {
  if (!selectedTask.value) return
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  adding.value = true
  try {
    const formData = new FormData()
    formData.append('task_id', selectedTask.value.task_id)
    formData.append('title_type', addForm.title_type)
    formData.append('custom_title', addForm.custom_title)
    formData.append('description', addForm.description)
    formData.append('captcha_verify_param', captchaParam)
    if (itemCoverFile.value) {
      const ossKey = await uploadCoverToOSS(itemCoverFile.value)
      if (ossKey) formData.append('oss_cover_key', ossKey)
    }

    await api.post(`/documents/libraries/${libId}/items`, formData)
    ElMessage.success('文档已添加')
    showAddDialog.value = false
    selectedTask.value = null
    addForm.title_type = 'smart'
    addForm.custom_title = ''
    addForm.description = ''
    clearItemCover()
    loadItems()
  } catch (e) {
    ElMessage.error(e.message || '添加失败')
  } finally {
    adding.value = false
  }
}

async function handleDelete(itemId) {
  try {
    await api.delete(`/documents/items/${itemId}`)
    ElMessage.success('已移除')
    loadItems()
  } catch (e) {
    ElMessage.error(e.message || '删除失败')
  }
}

async function handlePinCmd(it, cmd) {
  if (cmd === 'unpin') {
    try {
      await api.post(`/documents/items/${it.id}/pin`, null, { params: { pinned: false } })
      ElMessage.success('已取消置顶')
      it.is_pinned = false
      loadItems()
    } catch (e) { ElMessage.error(e.message || '操作失败') }
  } else {
    try {
      await api.post(`/documents/items/${it.id}/pin`, null, { params: { pinned: true } })
      ElMessage.success('已置顶')
      it.is_pinned = true
      loadItems()
    } catch (e) { ElMessage.error(e.message || '操作失败') }
  }
}

function goTask(taskId) {
  router.push({ path: `/task/${taskId}`, query: { lib_id: libId } })
}

onMounted(() => { loadLibrary(); nextTick(() => { document.querySelectorAll('.clean-back .el-page-header__back').forEach(el => { el.removeAttribute('role'); el.removeAttribute('tabindex'); }) }) })
</script>

<style scoped>
.doc-detail-view { margin: 0 auto; }
.page-title { font-size: 18px; font-weight: 700; color: var(--y2w-text-h); letter-spacing: 0.02em; }

.deleted-banner { text-align: center; padding: 40px 20px; color: var(--y2w-text-muted); font-size: 14px; }

.toolbar { display: flex; gap: 8px; margin: 20px 0 16px; }
.toolbar-spacer { flex: 1; }
.add-btn {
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
.el-button.add-btn:hover {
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

.item-list { display: flex; flex-direction: column; gap: 8px; }
.item-row {
  display: flex; align-items: center; gap: 12px;
  padding: 10px 12px; border-radius: 10px;
  background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.06);
  transition: all 0.25s ease;
}
.item-row:hover { border-color: rgba(42,219,92,0.15); background: rgba(42,219,92,0.03); }

.item-cover {
  width: 80px; height: 60px; border-radius: 6px; overflow: hidden; flex-shrink: 0;
  background: linear-gradient(135deg, rgba(42,219,92,0.06), rgba(0,0,0,0.3));
}
.item-cover-img { width: 100%; height: 100%; object-fit: cover; }
.item-cover-default { display: flex; align-items: center; justify-content: center; width: 100%; height: 100%; color: var(--y2w-green); }

.item-body { flex: 1; cursor: pointer; min-width: 0; }
.item-title { font-size: 13px; font-weight: 600; color: var(--y2w-text-primary); font-family: var(--y2w-font); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: flex; align-items: center; gap: 4px; }
.asr-tag {
  font-size: 10px;
  padding: 0px 4px;
  border-radius: 3px;
  font-weight: 500;
  flex-shrink: 0;
}
.asr-y2w {
  color: var(--y2w-green);
  background: rgba(42,219,92,0.1);
  border: 1px solid rgba(42,219,92,0.2);
  box-shadow:
    inset 0 1px 0 rgba(42,219,92,0.12),
    inset 0 -1px 0 rgba(42,219,92,0.04),
    0 1px 2px rgba(0,0,0,0.12);
}
.asr-doubao {
  color: #e6a23c;
  background: rgba(230,162,60,0.1);
  border: 1px solid rgba(230,162,60,0.2);
  box-shadow:
    inset 0 1px 0 rgba(230,162,60,0.12),
    inset 0 -1px 0 rgba(230,162,60,0.04),
    0 1px 2px rgba(0,0,0,0.12);
}
.item-desc { font-size: 11px; color: var(--y2w-text-muted); margin-top: 2px; }
.item-meta { font-size: 10px; color: rgba(255,255,255,0.25); margin-top: 2px; }

.item-actions { display: flex; gap: 0; flex-shrink: 0; align-items: center; }
.item-actions > * { margin-left: 6px; }
.item-actions > :first-child { margin-left: 0; }
.action-btn { min-width: 32px !important; }
.action-btn--active { color: var(--y2w-green) !important; border-color: rgba(42,219,92,0.25) !important; background: rgba(42,219,92,0.08) !important; }

.task-list { max-height: 300px; overflow-y: auto; }
.task-item { padding: 8px 10px; border-radius: 6px; cursor: pointer; transition: background 0.15s; }
.task-item:hover, .task-item--sel { background: rgba(42,219,92,0.08); }
.task-title { font-size: 12px; font-weight: 600; color: var(--y2w-text-primary); }
.task-meta { font-size: 10px; color: var(--y2w-text-muted); margin-top: 1px; }
.sel-task-card {
  background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.06);
  border-radius: 8px; padding: 12px 14px; margin-top: 16px; margin-bottom: 16px;
}
.sel-task-title { font-size: 13px; font-weight: 600; color: var(--y2w-text-primary); font-family: var(--y2w-font); }
.sel-task-meta { font-size: 11px; color: var(--y2w-text-muted); margin-top: 4px; }

.filter-panel {
  background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06);
  border-radius: 10px; padding: 14px; margin-top: 8px; margin-bottom: 12px;
}
.filter-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.filter-input { flex: 1; min-width: 120px; }
.filter-date { flex: 0 0 calc(50% - 4px); min-width: 0; }
.filter-btn {
  flex-shrink: 0; min-width: 60px;
  background: rgba(255,255,255,0.06) !important;
  border: 1px solid rgba(255,255,255,0.10) !important;
  border-radius: var(--y2w-r-sm) !important;
  color: #d9d9d6 !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.10), inset 0 -1px 0 rgba(255,255,255,0.04), inset 1px 0 0 rgba(255,255,255,0.04), inset -1px 0 0 rgba(255,255,255,0.04), 0 1px 3px rgba(0,0,0,0.15) !important;
}
.el-button.filter-btn:hover {
  background: rgba(255,255,255,0.10) !important;
  border-color: rgba(255,255,255,0.16) !important;
  color: #fff !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.14), inset 0 -1px 0 rgba(255,255,255,0.06), inset 1px 0 0 rgba(255,255,255,0.06), inset -1px 0 0 rgba(255,255,255,0.06), 0 2px 6px rgba(0,0,0,0.2) !important;
}

.cancel-btn {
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
.el-button.cancel-btn:hover {
  background: rgba(245,108,108,0.1) !important;
  border-color: rgba(245,108,108,0.25) !important;
  color: var(--y2w-text-muted) !important;
}

.confirm-btn {
  background: rgba(255,255,255,0.06) !important;
  border: 1px solid rgba(255,255,255,0.10) !important;
  border-radius: var(--y2w-r-sm) !important;
  color: #d9d9d6 !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.10), inset 0 -1px 0 rgba(255,255,255,0.04), inset 1px 0 0 rgba(255,255,255,0.04), inset -1px 0 0 rgba(255,255,255,0.04), 0 1px 3px rgba(0,0,0,0.15) !important;
}
.el-button.confirm-btn:hover {
  background: rgba(255,255,255,0.10) !important;
  border-color: rgba(255,255,255,0.16) !important;
  color: #fff !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.14), inset 0 -1px 0 rgba(255,255,255,0.06), inset 1px 0 0 rgba(255,255,255,0.06), inset -1px 0 0 rgba(255,255,255,0.06), 0 2px 6px rgba(0,0,0,0.2) !important;
}

.task-list { max-height: 360px; overflow-y: auto; }
.task-item {
  display: flex; align-items: center; gap: 8px;
  padding: 12px 14px; border-radius: 8px; cursor: pointer;
  transition: all 0.15s ease;
}
.task-item:hover {
  background: rgba(255,255,255,0.08);
  border-radius: 6px;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.12),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    0 0 0 1px rgba(255,255,255,0.12),
    0 1px 4px rgba(0,0,0,0.15);
}
.task-item + .task-item { margin-top: 4px; }
.task-item-main { flex: 1; min-width: 0; }
.task-title { font-size: 13px; font-weight: 600; color: var(--y2w-text-primary); font-family: var(--y2w-font); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: flex; align-items: center; gap: 4px; }
.task-meta { font-size: 11px; color: var(--y2w-text-muted); margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.task-item-arrow { color: var(--y2w-text-muted); flex-shrink: 0; opacity: 0; transition: opacity 0.15s; }
.task-item:hover .task-item-arrow { opacity: 0.5; }
.task-empty { text-align: center; padding: 40px 20px; color: var(--y2w-text-muted); font-size: 13px; }

.search-input { margin-bottom: 8px; }

.empty-state { text-align: center; padding: 60px 20px; color: var(--y2w-text-muted); }
.pagination { display: flex; justify-content: center; margin-top: 24px; }
/* 封面上传（文档条目） */
.cover-upload { display: flex; flex-direction: column; gap: 6px; }
.cover-upload-label { cursor: pointer; display: block; }
.cover-preview { border-radius: 6px; overflow: hidden; }
.cover-preview-img { width: 100%; height: 100%; object-fit: cover; }
.cover-placeholder {
  display: flex; align-items: center; justify-content: center;
  border-radius: 6px; border: 1px dashed rgba(255,255,255,0.12);
  background: linear-gradient(135deg, rgba(42,219,92,0.06), rgba(0,0,0,0.3));
  transition: all 0.2s;
}
.cover-placeholder:hover { border-color: rgba(42,219,92,0.3); }
.cover-placeholder-inner {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  color: var(--y2w-green); opacity: 0.4;
}
.cover-clear { font-size: 11px; color: #f56c6c; cursor: pointer; }
.cover-clear:hover { text-decoration: underline; }

/* 提交蒙版 */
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

.item-cover-ph, .item-cover-pv { width: 120px; height: 68px; }
.item-cover-ph .cover-placeholder-icon { width: 20px; height: 20px; }
.item-cover-ph .cover-placeholder-inner { gap: 2px; font-size: 10px; }

/* -- Mobile -- */
@media (max-width: 640px) {
  :deep(.doc-dialog) {
    width: 95vw !important;
    margin: 0 auto;
  }
  .task-list {
    max-height: calc(100vh - 320px) !important;
  }
  .filter-row {
    gap: 10px;
  }
  .filter-input {
    flex: 1;
    min-width: 0;
  }
  .task-list { max-height: 45vh; }
}
</style>

<style>
/* Radio 选中圆点液态玻璃效果 */
.doc-dialog .el-radio__inner {
  background: rgba(255,255,255,0.04) !important;
  border: 1px solid rgba(255,255,255,0.15) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.08),
    inset 0 -1px 0 rgba(255,255,255,0.03),
    0 1px 2px rgba(0,0,0,0.12) !important;
  transition: all 0.2s ease !important;
}
.doc-dialog .el-radio__inner:hover {
  border-color: rgba(255,255,255,0.25) !important;
  background: rgba(255,255,255,0.06) !important;
}
.doc-dialog .el-radio__input.is-checked .el-radio__inner {
  background: rgba(255,255,255,0.1) !important;
  border-color: rgba(255,255,255,0.2) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.12),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    inset 1px 0 0 rgba(255,255,255,0.04),
    inset -1px 0 0 rgba(255,255,255,0.04),
    0 1px 3px rgba(0,0,0,0.15) !important;
}
.doc-dialog .el-radio__input.is-checked .el-radio__inner::after {
  background: linear-gradient(155deg, rgba(150,240,160,0.95) 0%, rgba(42,219,92,0.85) 40%, rgba(20,100,40,0.95) 100%) !important;
  box-shadow:
    inset 0 1px 2px rgba(255,255,255,0.35),
    inset 0 -1px 1px rgba(0,0,0,0.2),
    0 0 4px rgba(42,219,92,0.3) !important;
  width: 8px !important;
  height: 8px !important;
}
.doc-dialog .el-radio__input.is-checked + .el-radio__label { color: var(--y2w-text-h) !important; }
@media (max-width: 640px) {
  .filter-date { width: 100% !important; }
}
</style>

<style>
/* Radio 选中圆点液态玻璃效果（非 scoped，确保优先级） */
.doc-dialog .el-radio__input.is-checked .el-radio__inner {
  background: rgba(255,255,255,0.06) !important;
  border-color: rgba(255,255,255,0.15) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,0.10),
    inset 0 -1px 0 rgba(255,255,255,0.04),
    0 1px 3px rgba(0,0,0,0.15) !important;
}
.doc-dialog .el-radio__input.is-checked .el-radio__inner::after {
  width: 8px !important;
  height: 8px !important;
  background: linear-gradient(160deg, rgba(180,245,190,0.7) 0%, rgba(42,219,92,0.5) 30%, rgba(15,70,30,0.85) 70%, rgba(10,50,22,0.9) 100%) !important;
  background-color: transparent !important;
  box-shadow:
    inset 0 2px 3px rgba(255,255,255,0.6),
    inset 0 -2px 2px rgba(0,0,0,0.25),
    0 0 8px rgba(42,219,92,0.4),
    0 0 2px rgba(255,255,255,0.2) !important;
}
</style>

<!-- 非 scoped: el-dialog teleport 到 body 后 scoped 样式无法穿透 -->
<style>
.doc-dialog-footer .action-btn-cancel {
  background: rgba(255,255,255,0.04) !important;
  border-color: rgba(255,255,255,0.08) !important;
  color: var(--y2w-text-muted, #999) !important;
}
.doc-dialog-footer .action-btn-cancel:hover {
  background: rgba(245,108,108,0.1) !important;
  border-color: rgba(245,108,108,0.25) !important;
  color: #f56c6c !important;
}
.doc-dialog-footer .action-btn-retry {
  background: rgba(255,255,255,0.04) !important;
  border-color: rgba(255,255,255,0.08) !important;
  color: var(--y2w-text-h, #e0e0e0) !important;
}
.doc-dialog-footer .action-btn-retry:hover {
  background: rgba(255,255,255,0.08) !important;
  border-color: rgba(255,255,255,0.15) !important;
  color: #fff !important;
}
</style>