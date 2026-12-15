import { onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { authState } from '../utils/auth'
import api from '../utils/api'

// 翻页、重试和后台轮询共享请求序号，只有当前用户当前页的最新响应可以更新列表。
export function useTaskList() {
  const loading = ref(false)
  const tasks = ref([])

  const total = ref(0)
  const currentPage = ref(1)
  const pageSize = 20

  // 已弹出过失败提示的任务ID集合，避免轮询时重复弹窗
  const notifiedFailures = new Set()

  let pollTimer = null
  let listRequest = 0
  let listPending = false
  let disposed = false

  // 智能标题重试中
  const retryingTitles = ref(new Map())

  // 重试失败的任务
  async function handleRetryTask(taskId) {
    try {
      await api.post(`/tasks/${taskId}/retry`)
      ElMessage.success('任务已重新提交')
      notifiedFailures.delete(taskId)
      loadTasks()
    } catch (e) {
      ElMessage.error(e.message || '重试失败')
    }
  }

  // 重试智能标题生成
  async function handleRetrySmartTitle(taskId) {
    retryingTitles.value.set(taskId, null)
    try {
      await api.post(`/tasks/${taskId}/retry-smart-title`)
      if (!retryingTitles.value.has(taskId)) return
      ElMessage.success('智能标题重新生成中，请稍候...')
      retryingTitles.value.set(taskId, setTimeout(() => retryingTitles.value.delete(taskId), 60000))
      schedulePoll()
    } catch (e) {
      ElMessage.error(e.message || '重试失败')
      retryingTitles.value.delete(taskId)
    }
  }

  // 加载任务列表
  async function loadTasks(options = {}) {
    const { silent = false } = options
    if (disposed || (silent && listPending)) return
    clearTimeout(pollTimer)
    const request = ++listRequest
    const page = currentPage.value
    const userNo = authState.user?.user_no
    const isCurrent = () => request === listRequest && page === currentPage.value && userNo === authState.user?.user_no
    if (!authState.user) {
      loading.value = false
      tasks.value = []
      total.value = 0
      return
    }
    listPending = true
    if (!silent) loading.value = true
    try {
      const data = await api.get('/tasks/list', {
        params: { page, page_size: pageSize },
      })
      if (!isCurrent()) return
      if (silent) {
        mergeTasks(data.items || [])
      } else {
        tasks.value = data.items || []
      }
      total.value = data.total || 0
      for (const task of tasks.value) {
        const timer = retryingTitles.value.get(task.task_id)
        if (timer && task.smart_title) {
          clearTimeout(timer)
          retryingTitles.value.delete(task.task_id)
          ElMessage.success('智能标题已生成')
        }
      }
    } catch (e) {
      if (isCurrent()) ElMessage.error('加载任务列表失败')
    } finally {
      if (isCurrent()) {
        listPending = false
        loading.value = false
        schedulePoll()
      }
    }
  }

  // 静默合并任务数据，避免整体替换导致表格跳动
  function mergeTasks(newItems) {
    const oldMap = new Map(tasks.value.map(t => [t.task_id, t]))
    tasks.value = newItems.map(fresh => {
      const task = oldMap.get(fresh.task_id)
      if (!task) return fresh
      if (task.status !== 'failed' && fresh.status === 'failed' && fresh.error_message && !notifiedFailures.has(fresh.task_id)) {
        notifiedFailures.add(fresh.task_id)
        ElMessage.error(fresh.error_message)
      }
      return Object.assign(task, fresh)
    })
  }

  // 标题和任务共用一个定时器。收到当前页响应之后再排下一次，慢请求不会叠加。
  function schedulePoll() {
    clearTimeout(pollTimer)
    if (disposed || listPending) return
    const active = tasks.value.some(t => ['uploading', 'pending', 'queued', 'processing'].includes(t.status))
    if (!active && !retryingTitles.value.size) return
    pollTimer = setTimeout(() => loadTasks({ silent: true }), retryingTitles.value.size ? 3000 : 5000)
  }

  function stopPolling() {
    listRequest++
    listPending = false
    clearTimeout(pollTimer)
    for (const timer of retryingTitles.value.values()) clearTimeout(timer)
    retryingTitles.value.clear()
  }

  watch(() => authState.user?.user_no, () => {
    stopPolling()
    notifiedFailures.clear()
    tasks.value = []
    total.value = 0
    currentPage.value = 1
    loadTasks()
  })
  onMounted(loadTasks)
  onUnmounted(() => {
    disposed = true
    stopPolling()
  })
  return { loading, tasks, total, currentPage, pageSize, retryingTitles, loadTasks, handleRetryTask, handleRetrySmartTitle }
}
