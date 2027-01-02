/**
 * 任务上传内核（从 HomeView 抽出）
 *
 * 为什么抽出来：上传链路（init → 分片 XHR → 心跳 → OSS 直传 → 错误解析）
 * 原来有 300 行内嵌在 HomeView 里，而站内助手的上传卡片要走同一套接口。
 * 复制一份必然漂移，所以两边共用本 composable。
 *
 * 调用方只需提供两个回调：
 *   onTaskCreated(taskId, file, initData)  —— 任务创建后（可选，用于插入进度条）
 *   onSettled(taskId, result)              —— 每个任务上传结束（成功或失败）
 *
 * 用法：
 *   const { uploadingTasks, uploadFiles, cancelUpload } = useTaskUpload({ onSettled })
 *   const ids = await uploadFiles(files, { asrModel: 'doubao_v2', useOss: false })
 */
import { reactive, markRaw } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../utils/api'
import { multipart } from './ossMultipart'

const HEARTBEAT_INTERVAL = 10000   // 每 10 秒报告一次已上传字节数

export function useTaskUpload({ onTaskCreated = null, onSettled = null } = {}) {
  const uploadingTasks = reactive({})
  const heartbeatTimers = {}

  function startHeartbeat(taskId) {
    stopHeartbeat(taskId)
    heartbeatTimers[taskId] = setInterval(() => {
      const uploadedBytes = Number(uploadingTasks[taskId]?.uploadedBytes) || 0
      api.post(`/tasks/${taskId}/heartbeat`, { uploaded_bytes: uploadedBytes }).catch(() => {})
    }, HEARTBEAT_INTERVAL)
  }

  function stopHeartbeat(taskId) {
    if (heartbeatTimers[taskId]) {
      clearInterval(heartbeatTimers[taskId])
      delete heartbeatTimers[taskId]
    }
  }

  function parseUploadError(xhr, fallback = '上传失败') {
    try {
      return JSON.parse(xhr.responseText)?.detail || fallback
    } catch (_) {
      return fallback
    }
  }

  function waitBeforeRetry(attempt) {
    return new Promise(resolve => setTimeout(resolve, Math.min(3000, 500 * (2 ** attempt))))
  }

  function settle(taskId, result) {
    delete uploadingTasks[taskId]
    if (typeof onSettled === 'function') {
      try { onSettled(taskId, result) } catch (e) { console.error('[upload] onSettled 回调异常:', e) }
    }
  }

  /* ---------------- OSS 直传 ---------------- */
  async function switchToLocal(taskId, file, state) {
    const config = await api.post('/tasks/upload/' + taskId + '/oss/local')
    if (uploadingTasks[taskId] !== state || state.cancelled) return
    ElMessage.info('云预算保护已生效，在原任务中从头上传到本机')
    return uploadToServer(file, taskId, config.chunk_size, config.chunk_max_retries)
  }

  async function uploadParts(file, taskId, init) {
    if (uploadingTasks[taskId]) return
    const controller = markRaw(new AbortController())
    uploadingTasks[taskId] = { controller, progress: 0, uploadedBytes: 0, phase: 'uploading', detail: '正在连接 OSS…' }
    const state = uploadingTasks[taskId]
    startHeartbeat(taskId)
    let result
    try {
      try {
        await multipart(file, taskId, init, state, controller.signal)
      } catch (e) {
        if (!e.fallback || controller.signal.aborted) throw e
        return await switchToLocal(taskId, file, state)
      }
      ElMessage.success('文件上传完成，开始转写')
      result = { ok: true, taskId }
    } catch (e) {
      if (controller.signal.aborted) return
      const reason = e.message || '上传中断，请选择原文件继续'
      ElMessage.error(reason)
      // Keep the server session available for a retry until normal stale cleanup.
      result = { ok: false, taskId, reason }
    } finally {
      if (uploadingTasks[taskId] === state) {
        stopHeartbeat(taskId)
        if (result) settle(taskId, result)
        else delete uploadingTasks[taskId]
      }
    }
  }

  function resumeUpload(row, file) {
    if (file.name !== row.original_filename || file.size !== row.file_size) {
      ElMessage.error('请选择原文件，名称和大小需要与原任务一致')
      return
    }
    return uploadParts(file, row.task_id, null)
  }

  function detachUpload(taskId) {
    const state = uploadingTasks[taskId]
    if (state) {
      state.cancelled = true
      state.controller?.abort()
      state.xhr?.abort()
    }
    stopHeartbeat(taskId)
    delete uploadingTasks[taskId]
  }

  async function uploadToOSS(file, taskId, ossUploadUrl, ossKey) {
    uploadingTasks[taskId] = { progress: 0, uploadedBytes: 0, xhr: null }
    startHeartbeat(taskId)

    const xhr = new XMLHttpRequest()
    uploadingTasks[taskId].xhr = xhr

    xhr.upload.onprogress = (e) => {
      const state = uploadingTasks[taskId]
      if (!state) return
      state.uploadedBytes = Math.max(state.uploadedBytes || 0, Number(e.loaded) || 0)
      if (e.lengthComputable) {
        state.progress = Math.round((e.loaded / e.total) * 90)
      }
    }

    xhr.onload = async () => {
      if (uploadingTasks[taskId]) uploadingTasks[taskId].xhr = null
      stopHeartbeat(taskId)
      if (xhr.status >= 200 && xhr.status < 300) {
        if (uploadingTasks[taskId]) uploadingTasks[taskId].progress = 95
        try {
          const state = uploadingTasks[taskId]
          const result = await api.post(`/tasks/upload/${taskId}/finalize-oss`, null, {
            params: { oss_key: ossKey },
            timeout: 30000,
          })
          if (result.local_fallback) return await switchToLocal(taskId, file, state)
          ElMessage.success('文件上传完成，开始转写')
          settle(taskId, { ok: true, taskId })
        } catch (e) {
          ElMessage.error(e.message || '任务确认失败')
          settle(taskId, { ok: false, taskId, reason: e.message })
        }
      } else {
        ElMessage.error(`OSS 上传失败 (HTTP ${xhr.status})，请检查 CORS 配置`)
        api.post(`/tasks/${taskId}/cancel`).catch(() => {})
        settle(taskId, { ok: false, taskId, reason: `OSS HTTP ${xhr.status}` })
      }
    }

    xhr.onerror = () => {
      stopHeartbeat(taskId)
      const reason = xhr.status === 0
        ? '请求被拦截（CORS 或 mixed content），请确认：\n1. OSS Bucket 已配置 CORS（方法: PUT+OPTIONS，来源: *，允许头: Content-Type）\n2. 站点和 OSS 均使用 HTTPS'
        : `网络错误 (status=${xhr.status})`
      ElMessage({ message: reason, type: 'error', duration: 8000 })
      api.post(`/tasks/${taskId}/cancel`).catch(() => {})
      settle(taskId, { ok: false, taskId, reason })
    }

    xhr.onabort = () => {
      stopHeartbeat(taskId)
    }

    xhr.onloadend = () => {
      if (uploadingTasks[taskId]) uploadingTasks[taskId].xhr = null
    }

    xhr.open('PUT', ossUploadUrl)
    // 跨域到 OSS 不需要 cookie，所以不设 withCredentials
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.send(file)
  }

  /* ---------------- 直连分片上传 ---------------- */
  function uploadChunkOnce(file, taskId, chunkIndex, chunkSize) {
    const state = uploadingTasks[taskId]
    const chunkOffset = chunkIndex * chunkSize
    const chunk = file.slice(chunkOffset, Math.min(file.size, chunkOffset + chunkSize))

    return new Promise((resolve, reject) => {
      if (!state || state.cancelled) {
        reject({ aborted: true })
        return
      }

      const xhr = new XMLHttpRequest()
      state.xhr = xhr

      xhr.upload.onprogress = (e) => {
        if (!uploadingTasks[taskId]) return
        state.uploadedBytes = chunkOffset + (Number(e.loaded) || 0)
        if (!e.lengthComputable) return
        // 当前分片收到服务端响应前不显示该片的最终百分比
        const transmitted = Math.min(e.loaded, Math.max(0, chunk.size - 1))
        const transmittedProgress = Math.round(((chunkOffset + transmitted) / file.size) * 100)
        const confirmedTarget = Math.round(((chunkOffset + chunk.size) / file.size) * 100)
        state.progress = Math.max(state.progress, Math.min(99, confirmedTarget - 1, transmittedProgress))
      }

      xhr.onload = () => {
        state.xhr = null
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText))
          } catch (_) {
            reject(new Error('分片响应格式错误'))
          }
        } else {
          reject(new Error(parseUploadError(xhr, `分片 ${chunkIndex + 1} 上传失败`)))
        }
      }
      xhr.onerror = () => {
        state.xhr = null
        reject(new Error('网络错误，分片上传中断'))
      }
      xhr.onabort = () => {
        state.xhr = null
        reject({ aborted: true })
      }

      const params = new URLSearchParams({
        chunk_index: String(chunkIndex),
        chunk_offset: String(chunkOffset),
        chunk_size: String(chunk.size),
      })
      xhr.open('POST', `/api/tasks/upload/${taskId}/chunk?${params}`)
      xhr.withCredentials = true
      xhr.setRequestHeader('Content-Type', 'application/octet-stream')
      xhr.send(chunk)
    })
  }

  async function uploadChunkWithRetry(file, taskId, chunkIndex, chunkSize, maxRetries) {
    let lastError = null
    for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
      try {
        return await uploadChunkOnce(file, taskId, chunkIndex, chunkSize)
      } catch (e) {
        if (e?.aborted || uploadingTasks[taskId]?.cancelled) throw e
        lastError = e
        if (attempt < maxRetries) await waitBeforeRetry(attempt)
      }
    }
    throw lastError || new Error('分片上传失败')
  }

  async function uploadToServer(file, taskId, configuredChunkSize, configuredMaxRetries) {
    const chunkSize = Math.max(1, Number(configuredChunkSize) || file.size)
    const maxRetries = Math.max(0, Number(configuredMaxRetries) || 0)
    const totalChunks = Math.ceil(file.size / chunkSize)
    uploadingTasks[taskId] = {
      progress: 0, uploadedBytes: 0, phase: 'uploading', xhr: null, cancelled: false,
    }
    startHeartbeat(taskId)

    try {
      for (let chunkIndex = 0; chunkIndex < totalChunks; chunkIndex += 1) {
        const result = await uploadChunkWithRetry(file, taskId, chunkIndex, chunkSize, maxRetries)
        const state = uploadingTasks[taskId]
        if (!state || state.cancelled) return
        state.uploadedBytes = result.received_size
        state.progress = Math.min(100, Math.round((result.received_size / file.size) * 100))
      }

      const state = uploadingTasks[taskId]
      if (!state || state.cancelled) return
      state.phase = 'confirming'
      state.progress = 100

      await api.post(`/tasks/upload/${taskId}/complete`, null, { timeout: 30000 })
      stopHeartbeat(taskId)
      ElMessage.success('文件上传完成，开始转写')
      settle(taskId, { ok: true, taskId })
    } catch (e) {
      const state = uploadingTasks[taskId]
      if (!state || state.cancelled || e?.aborted) return
      stopHeartbeat(taskId)
      ElMessage.error(e.message || '文件上传失败')
      api.post(`/tasks/${taskId}/cancel`).catch(() => {})
      settle(taskId, { ok: false, taskId, reason: e.message || '上传失败' })
    }
  }

  /**
   * 上传一批文件：逐个 init 后立即开始上传（不等待完成）。
   * 返回新建的 taskId 数组。
   */
  async function uploadFiles(files, { asrModel = 'doubao_v2', useOss = false } = {}) {
    const taskIds = []
    for (const file of files) {
      try {
        const initData = await api.post('/tasks/upload/init', null, {
          params: { filename: file.name, file_size: file.size, asr_model: asrModel, use_oss: useOss, multipart: useOss },
          timeout: useOss ? 60000 : 10000,
        })
        const taskId = initData.task_id
        taskIds.push(taskId)
        if (typeof onTaskCreated === 'function') {
          try { onTaskCreated(taskId, file, initData) } catch (e) { console.error('[upload] onTaskCreated 回调异常:', e) }
        }
        if (initData.oss_multipart) {
          uploadParts(file, taskId, initData)
        } else if (initData.oss_upload_url) {
          uploadToOSS(file, taskId, initData.oss_upload_url, initData.oss_key)
        } else {
          if (initData.local_fallback) ElMessage.info('云预算不足或云服务不可用，已切换本地上传')
          uploadToServer(file, taskId, initData.chunk_size, initData.chunk_max_retries)
        }
      } catch (e) {
        ElMessage.error(e.message || `「${file.name}」初始化上传任务失败`)
      }
    }
    return taskIds
  }

  /** 取消一个上传中的任务：先中止 XHR，再通知后端取消。 */
  async function cancelUpload(taskId) {
    detachUpload(taskId)
    await api.post(`/tasks/${taskId}/cancel`)
  }

  function progressOf(taskId) {
    return uploadingTasks[taskId]?.progress || 0
  }

  function isConfirming(taskId) {
    return uploadingTasks[taskId]?.phase === 'confirming'
  }

  function isUploadingLocally(taskId) {
    const state = uploadingTasks[taskId]
    return state?.xhr != null || (state?.controller && state.phase === 'uploading')
  }

  function stopAllHeartbeats() {
    Object.keys(heartbeatTimers).forEach(stopHeartbeat)
  }

  return {
    uploadingTasks,
    uploadFiles,
    detachUpload,
    resumeUpload,
    cancelUpload,
    progressOf,
    isConfirming,
    isUploadingLocally,
    stopAllHeartbeats,
    stopHeartbeat,
  }
}
