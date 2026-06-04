/**
 * 全局认证状态管理
 * 使用 Vue 3 reactive 简易状态管理（无需 Pinia/Vuex）
 */
import { reactive } from 'vue'
import api from '../utils/api'

export const authState = reactive({
  user: null,        // 当前用户信息
  loaded: false,     // 是否已尝试加载
})

/**
 * 获取当前用户信息
 */
export async function fetchCurrentUser() {
  try {
    const data = await api.get('/auth/me')
    authState.user = data
    authState.loaded = true
    return data
  } catch {
    authState.user = null
    authState.loaded = true
    return null
  }
}

/**
 * 游客登录
 */
export async function guestLogin() {
  const data = await api.post('/auth/guest')
  authState.user = data.user
  return data
}

/**
 * 账号密码登录
 */
export async function login(username, password, captchaId, captchaAnswer) {
  const data = await api.post('/auth/login', {
    username,
    password,
    captcha_id: captchaId,
    captcha_answer: captchaAnswer,
  })
  authState.user = data.user
  return data
}

/**
 * 注册
 */
export async function register(username, displayName, password, captchaId, captchaAnswer) {
  const data = await api.post('/auth/register', {
    username,
    display_name: displayName,
    password,
    captcha_id: captchaId,
    captcha_answer: captchaAnswer,
  })
  authState.user = data.user
  return data
}

/**
 * 退出登录
 */
export async function logout() {
  try {
    await api.post('/auth/logout')
  } catch {
    // 忽略退出失败
  }
  authState.user = null
}

/**
 * 判断是否管理员或 TOP
 */
export function isAdmin() {
  return authState.user && ['admin', 'top'].includes(authState.user.user_type)
}

/**
 * 判断是否 TOP
 */
export function isTop() {
  return authState.user?.user_type === 'top'
}

/**
 * 判断是否已登录
 */
export function isLoggedIn() {
  return !!authState.user
}
