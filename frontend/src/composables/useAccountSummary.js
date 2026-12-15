import { onMounted, onUnmounted, ref, watch } from 'vue'
import { authState, fetchQuota } from '../utils/auth'
import { syncAccountTheme } from '../utils/theme'
import api from '../utils/api'

export function useAccountSummary() {
  const feedbackUnread = ref(0)
  const quotaInfo = ref(null)
  let timer
  let quotaRequest = 0
  let unreadRequest = 0

  async function loadQuota() {
    if (!authState.user) return
    const request = ++quotaRequest
    try {
      const data = await fetchQuota()
      if (request === quotaRequest) quotaInfo.value = data
    } catch (e) {
      console.error('Failed to load quota:', e)
    }
  }

  async function loadUnread() {
    if (!authState.user || document.hidden) return
    const request = ++unreadRequest
    try {
      const data = await api.get('/feedback/unread-count')
      if (request === unreadRequest) feedbackUnread.value = data.unread_count || 0
    } catch (e) {
      console.error('Failed to load feedback unread count:', e)
    }
  }

  // 绑定手机等操作会更新同一用户的资料，仍需刷新额度。
  watch(() => authState.user, (user, previous, onCleanup) => {
    if (!user || user.user_no !== previous?.user_no) {
      quotaInfo.value = null
      feedbackUnread.value = 0
      syncAccountTheme()
    }
    if (!user) return
    loadQuota()
    loadUnread()
    timer = setInterval(loadUnread, 30_000)
    onCleanup(() => {
      ++quotaRequest
      ++unreadRequest
      clearInterval(timer)
    })
  }, { immediate: true, flush: 'sync' })

  onMounted(() => {
    window.addEventListener('feedback:read', loadUnread)
    document.addEventListener('visibilitychange', loadUnread)
  })
  onUnmounted(() => {
    window.removeEventListener('feedback:read', loadUnread)
    document.removeEventListener('visibilitychange', loadUnread)
  })
  return { feedbackUnread, quotaInfo, loadQuota }
}
