import { onScopeDispose, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../utils/api'

// 轮询只读状态。详情在文件已更新后重新加载一次，避免长文和逐句时间轴反复传输。
export function useOptimizationPolling({ task, taskId, libId, loadTask }) {
  const retryingOpt = ref(false)
  let current = null
  let timer, timeout

  function stop() {
    clearTimeout(timer)
    clearTimeout(timeout)
    current = null
    retryingOpt.value = false
  }

  function begin(notify) {
    stop()
    retryingOpt.value = true
    const run = { id: taskId.value, library: libId.value, previous: task.value.optimized_updated_at, notify }
    current = run
    timeout = setTimeout(() => {
      stop()
      ElMessage.warning('生成时间较长，请稍后刷新页面查看')
    }, 30 * 60 * 1000)
    return run
  }

  function schedule(run) {
    if (run === current) timer = setTimeout(() => poll(run), 3000)
  }

  async function poll(run) {
    if (run !== current) return
    try {
      const params = { summary_only: true }
      if (run.library) params.lib_id = run.library
      const summary = await api.get(`/tasks/${run.id}`, { params })
      if (run !== current) return
      if (summary.optimization_status === 'processing') return schedule(run)
      const changed = summary.optimized_updated_at && summary.optimized_updated_at !== run.previous
      if (changed || summary.status !== 'completed') {
        const result = await loadTask()
        if (run !== current) return
        if (!result || result.optimization_status === 'processing') return schedule(run)
      }
      stop()
      if (run.notify) {
        if (changed) ElMessage.success('优化文本已重新生成')
        else ElMessage.error('优化文本生成失败，已保留原结果')
      }
    } catch (error) {
      if (run !== current) return
      if ([401, 403, 404].includes(error.status)) {
        stop()
        ElMessage.error(error.message)
      } else {
        // 短暂断网不代表模型失败。等本次请求结束再排下一次。
        schedule(run)
      }
    }
  }

  async function handleRetryOptimization() {
    if (retryingOpt.value || !task.value) return
    const original = task.value
    const hasText = Boolean(original.optimized_text?.trim())
    try {
      await ElMessageBox.confirm(
        hasText ? '重新生成成功后将替换当前优化文本，是否继续？' : '将重新调用模型生成优化文本，是否继续？',
        hasText ? '确认重新生成' : '确认重试',
        { confirmButtonText: '继续生成', cancelButtonText: '取消', type: 'warning', lockScroll: false },
      )
    } catch { return }
    if (original !== task.value || retryingOpt.value) return
    const run = begin(true)
    try {
      await api.post(`/tasks/${run.id}/retry-optimization`)
      if (run !== current) return
      ElMessage.success('优化文本重新生成中，请稍候...')
      schedule(run)
    } catch (error) {
      if (run !== current) return
      if (error.status === 409) return schedule(run)
      stop()
      ElMessage.error(error.message || '重试失败')
    }
  }

  // 刷新页面或重新打开文档时，恢复服务端仍在执行的任务。
  watch(task, data => {
    if (!current && data?.optimization_status === 'processing') schedule(begin(false))
  }, { flush: 'sync' })
  watch([taskId, libId], stop, { flush: 'sync' })
  onScopeDispose(stop)
  return { retryingOpt, handleRetryOptimization }
}
