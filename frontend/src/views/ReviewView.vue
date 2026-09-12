<template>
  <div class="review-view" v-loading="loading">
    <h2 class="page-title anim-fade-up">我的审核</h2>

    <div class="tab-bar anim-fade-up-d1">
      <div class="tab-slider" :style="{ transform: activeTab === 'my' ? 'translateX(0)' : 'translateX(100%)', width: `calc(100% / ${visibleTabs.length})` }"></div>
      <button
        v-for="t in visibleTabs" :key="t.key"
        :class="['tab-btn', { 'tab-btn--active': activeTab === t.key }]"
        @click="reviews = []; activeTab = t.key; page = 1; loadData()"
      >{{ t.label }}</button>
    </div>

    <!-- 我发起的审核 -->
    <div v-if="activeTab === 'my'" class="review-table anim-fade-up-d2">
      <el-table :data="reviews" style="width: 100%" v-loading="loading" empty-text="暂无审核记录">
        <el-table-column prop="library_title" label="文档库" min-width="180" />
        <el-table-column label="审核类型" width="100">
          <template #default="{ row }">
            <span class="review-tag" :class="row.review_type === 'ai' ? 'review-tag--ai' : 'review-tag--manual'">{{ row.review_type === 'ai' ? 'AI' : '人工' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="意见" min-width="150" show-overflow-tooltip />
        <el-table-column label="提交时间" width="160">
          <template #default="{ row }">{{ row.created_at?.slice(0, 16).replace('T',' ') }}</template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 待我审批（管理员） -->
    <div v-if="activeTab === 'pending'" class="review-table anim-fade-up-d2">
      <el-table :data="reviews" style="width: 100%" v-loading="loading" empty-text="暂无待审批内容">
        <el-table-column prop="library_title" label="文档库" min-width="160" />
        <el-table-column prop="submitter_name" label="提交者" width="100" />
        <el-table-column label="AI审核结果" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'rejected' ? 'danger' : 'warning'" size="small">
              {{ row.status === 'rejected' ? '不通过' : '待处理' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="AI意见" min-width="150" show-overflow-tooltip />
        <el-table-column label="提交时间" width="160">
          <template #default="{ row }">{{ row.created_at?.slice(0, 16).replace('T',' ') }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="success" @click="handleApprove(row.id)">通过</el-button>
            <el-button size="small" type="danger" @click="rejectTarget = row; showReject = true">驳回</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="pagination" v-if="total > pageSize">
      <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" v-model:current-page="page" @current-change="loadData" />
    </div>

    <!-- 驳回弹窗 -->
    <el-dialog v-model="showReject" title="驳回原因" width="400" class="doc-dialog" :lock-scroll="false">
      <el-input v-model="rejectReason" type="textarea" :rows="3" placeholder="请填写驳回原因" />
      <template #footer>
        <el-button @click="showReject = false">取消</el-button>
        <el-button type="danger" @click="handleReject">确认驳回</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../utils/api.js'
import { authState } from '../utils/auth.js'

const loading = ref(false)
const activeTab = ref('my')
const reviews = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const showReject = ref(false)
const rejectTarget = ref(null)
const rejectReason = ref('')

const isAdmin = computed(() => {
  const u = authState.user
  return u && (u.user_type === 'admin' || u.user_type === 'top')
})

const visibleTabs = computed(() => {
  const t = [{ key: 'my', label: '我发起的审核' }]
  if (isAdmin.value) t.push({ key: 'pending', label: '待我审批' })
  return t
})

function statusTag(s) {
  if (s === 'approved') return 'success'
  if (s === 'rejected') return 'danger'
  return 'warning'
}
function statusLabel(s) {
  if (s === 'approved') return '通过'
  if (s === 'rejected') return '驳回'
  return '待审核'
}

async function loadData() {
  loading.value = true
  try {
    const path = activeTab.value === 'my' ? '/documents/reviews/my' : '/documents/reviews/pending'
    const data = await api.get(path, { params: { page: page.value, page_size: pageSize } })
    reviews.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message || '加载失败')
  } finally {
    loading.value = false
  }
}

async function handleApprove(id) {
  try {
    await api.post(`/documents/reviews/${id}/approve`)
    ElMessage.success('已审核通过')
    loadData()
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
  }
}

async function handleReject() {
  if (!rejectReason.value.trim()) {
    ElMessage.warning('请填写驳回原因')
    return
  }
  try {
    await api.post(`/documents/reviews/${rejectTarget.value.id}/reject`, null, {
      params: { reason: rejectReason.value }
    })
    ElMessage.success('已驳回')
    showReject.value = false
    rejectReason.value = ''
    loadData()
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
  }
}

onMounted(loadData)
</script>

<style scoped>
.review-view { margin: 0 auto; }
.page-title { font-size: 18px; font-weight: 700; color: var(--y2w-text-h); letter-spacing: 0.02em; }

.tab-bar {
  position: relative; display: inline-flex; gap: 0;
  background: var(--y2w-bg-2); padding: 3px; border-radius: 8px;
  margin: 20px 0 16px;
}
.tab-slider {
  position: absolute; top: 3px; left: 3px;
  height: calc(100% - 6px);
  background: var(--y2w-bg-6);
  border: 1px solid var(--y2w-border-stronger);
  border-radius: 6px;
  box-shadow: inset 0 1px 0 var(--y2w-bg-8), inset 0 -1px 0 var(--y2w-bg-3), 0 1px 4px var(--y2w-inset-lo);
  transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 0; pointer-events: none;
}
.tab-btn {
  position: relative; z-index: 1;
  padding: 6px 20px; font-size: 13px; font-weight: 500; font-family: var(--y2w-font);
  color: var(--y2w-text-muted); background: transparent; border: none;
  border-radius: 6px; cursor: pointer; transition: color 0.25s ease;
}
.tab-btn:hover { color: var(--y2w-text); }
.tab-btn--active { color: var(--y2w-text-h); }

.review-table {
  background: transparent; border-radius: 12px; overflow: hidden;
}

.pagination { display: flex; justify-content: center; margin-top: 24px; }
</style>

<style>
/* 审核表格透明 */
.review-table .el-table,
.review-table .el-table__inner-wrapper,
.review-table .el-table__header-wrapper,
.review-table .el-table__body-wrapper,
.review-table .el-table__body,
.review-table .el-table__header {
  background: transparent !important;
}
.review-table .el-table tr { background: transparent !important; }
.review-table th.el-table__cell { background: transparent !important; }
.review-table .el-table__body tr:hover > td.el-table__cell { background: var(--y2w-bg-3) !important; }

/* 审核类型标签 */
.review-tag {
  display: inline-block; padding: 2px 8px; border-radius: 4px;
  font-size: 11px; font-weight: 500; letter-spacing: 0.02em;
}
.review-tag--ai {
  background: var(--y2w-green-surface-soft); color: var(--y2w-green-light);
  border: 1px solid var(--y2w-green-muted);
}
.review-tag--manual {
  background: var(--y2w-warning-bg-soft); color: var(--y2w-warning);
  border: 1px solid var(--y2w-warning-border-soft);
}

/* 审核操作按钮 */
.review-table .el-button--success {
  background: var(--y2w-bg-5) !important;
  border: 1px solid var(--y2w-border-strong) !important;
  color: var(--y2w-text) !important;
  box-shadow: inset 0 1px 0 var(--y2w-inset-hi), 0 1px 3px var(--y2w-inset-lo) !important;
}
.review-table .el-button--success:hover {
  background: var(--y2w-green-surface) !important;
  border-color: var(--y2w-green-border) !important;
  color: var(--y2w-green-light) !important;
}
.review-table .el-button--danger {
  background: var(--y2w-bg-5) !important;
  border: 1px solid var(--y2w-border-strong) !important;
  color: var(--y2w-text) !important;
  box-shadow: inset 0 1px 0 var(--y2w-inset-hi), 0 1px 3px var(--y2w-inset-lo) !important;
}
.review-table .el-button--danger:hover {
  background: var(--y2w-danger-bg) !important;
  border-color: var(--y2w-danger-border) !important;
  color: var(--y2w-danger) !important;
}
</style>
