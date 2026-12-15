import { watch } from 'vue'
import { authState } from './auth'
import api from './api'

// 路由分块可能晚于主题请求加载。短暂复用同一份响应，后续进入页面仍能同步其他设备的改动。
const REUSE_MS = 10_000
let snapshot = null
watch(() => authState.user?.user_no, () => { snapshot = null }, { flush: 'sync' })

export async function readUserConfig() {
  if (!authState.user) return null
  if (!snapshot || Date.now() >= snapshot.expires) {
    const entry = { values: {}, expires: Infinity }
    snapshot = entry
    entry.request = api.get('/user/config', { skipAuthPrompt: true }).then(data => {
      // 等待期间用户可能已经主动修改设置，保留后写入的字段。
      entry.values = { ...data, ...entry.values }
      entry.expires = Date.now() + REUSE_MS
    }).catch(error => {
      if (snapshot === entry) snapshot = null
      throw error
    })
  }
  const entry = snapshot
  await entry.request
  return entry === snapshot ? entry.values : null
}

export function rememberSetting(key, value) {
  if (snapshot) snapshot.values[key] = value
}

export function saveSetting(key, value) {
  rememberSetting(key, value)
  if (!authState.user) return Promise.resolve()
  return api.put(`/user/config/${key}`, { value })
}
