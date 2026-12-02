/**
 * 站内助手的流式接口（SSE）。
 *
 * 单独一个文件而不复用 utils/api.js：axios 拿不到裸流，这里必须用 fetch +
 * ReadableStream 逐块解析 `data: {...}\n\n`。
 */
import { ElMessage } from 'element-plus'

const ENDPOINT = '/api/agent/chat'

/**
 * 与助手对话。
 * @param {{message:string, conversation_id?:string, context?:object}} body
 * @param {{onEvent:(evt:{event:string,data:any})=>void, signal?:AbortSignal}} options
 */
export async function streamChat(body, { onEvent, signal } = {}) {
  const response = await fetch(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    credentials: 'include',
    signal,
  })

  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent('auth:unauthorized', { detail: '登录已过期' }))
    throw new Error('登录已过期')
  }
  if (!response.ok) {
    let detail = `助手请求失败 (HTTP ${response.status})`
    try {
      const data = await response.json()
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : detail
    } catch (_) { /* 忽略解析失败 */ }
    throw new Error(detail)
  }
  if (!response.body) throw new Error('当前浏览器不支持流式响应')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  // eslint-disable-next-line no-constant-condition
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const chunk = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      const line = chunk.split('\n').find(item => item.startsWith('data:'))
      if (line) {
        const payload = line.slice(5).trim()
        if (payload) {
          try {
            onEvent(JSON.parse(payload))
          } catch (err) {
            console.warn('[agent] 无法解析事件:', payload.slice(0, 120), err)
          }
        }
      }
      boundary = buffer.indexOf('\n\n')
    }
  }
}

export async function fetchAgentConfig() {
  const response = await fetch('/api/agent/config', { credentials: 'include' })
  if (!response.ok) throw new Error('助手配置读取失败')
  return response.json()
}

export async function dropConversation(conversationId) {
  if (!conversationId) return
  try {
    await fetch(`/api/agent/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
      credentials: 'include',
    })
  } catch (err) {
    console.warn('[agent] 丢弃会话失败:', err)
  }
}

/**
 * 确认提交助手起草的反馈。
 *
 * 反馈的写库只发生在这里 —— 助手本身没有写反馈的工具，它只能起草。
 * 也就是说"用户点确认才算提交"是结构性保证，不是提示词约定。
 */
export async function confirmFeedback(token) {
  const response = await fetch('/api/agent/feedback/confirm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token }),
    credentials: 'include',
  })
  let data = null
  try {
    data = await response.json()
  } catch (_) { /* 忽略 */ }
  if (!response.ok) {
    throw new Error(data?.detail || `提交失败 (HTTP ${response.status})`)
  }
  return data
}

export function toastError(message) {
  ElMessage.error(message || '出错了')
}
