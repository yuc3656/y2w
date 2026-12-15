/**
 * 全局认证状态管理
 * 使用 Vue 3 reactive 简易状态管理（无需 Pinia/Vuex）
 */
import { reactive, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import api from '../utils/api'

const AUTH_REQUEST_CONFIG = { skipAuthPrompt: true }

export const authState = reactive({
  user: null,        // 当前用户信息
  loaded: false,     // 是否已尝试加载
})

watch(() => authState.user?.user_no, () => { api.defaults.accountVersion++ }, { flush: 'sync' })

// 首次路由和并行导航共享一次查询。刷新资料后仍可重新取值。
let currentUserRequest = null
export function fetchCurrentUser() {
  if (currentUserRequest) return currentUserRequest
  const previous = authState.user
  currentUserRequest = api.get('/auth/me', AUTH_REQUEST_CONFIG)
    .catch(() => null)
    .then(user => {
      if (authState.user === previous) authState.user = user
      authState.loaded = true
      return authState.user
    })
    .finally(() => { currentUserRequest = null })
  return currentUserRequest
}

/**
 * 游客登录
 */
export async function phoneLogin(phone, smsCode, captchaVerifyParam) {
  const data = await api.post('/auth/login/phone', {
    phone,
    sms_code: smsCode,
    captcha_verify_param: captchaVerifyParam || '',
  }, AUTH_REQUEST_CONFIG)
  authState.user = data.user
  return data
}

export async function guestLogin(captchaVerifyParam) {
  const data = await api.post('/auth/guest', {
    captcha_verify_param: captchaVerifyParam || '',
  }, AUTH_REQUEST_CONFIG)
  authState.user = data.user
  return data
}

/**
 * 账号密码登录
 */
export async function login(username, password, captchaVerifyParam) {
  const data = await api.post('/auth/login', {
    username,
    password,
    captcha_verify_param: captchaVerifyParam || '',
  }, AUTH_REQUEST_CONFIG)
  authState.user = data.user
  return data
}

/**
 * 注册
 */
export async function register(username, displayName, password, phone, smsCode, captchaVerifyParam) {
  const data = await api.post('/auth/register', {
    username,
    display_name: displayName,
    password,
    phone: phone || '',
    sms_code: smsCode || '',
    captcha_verify_param: captchaVerifyParam || '',
  }, AUTH_REQUEST_CONFIG)
  authState.user = data.user
  return data
}

/**
 * 发送短信验证码
 */
export async function sendSmsCode(phone, captchaVerifyParam, purpose) {
  return await api.post('/auth/sms/send', {
    phone,
    captcha_verify_param: captchaVerifyParam || '',
    purpose: purpose || '',
  }, AUTH_REQUEST_CONFIG)
}

/**
 * 绑定手机号
 */
export async function bindPhone(phone, smsCode) {
  const data = await api.post('/user/phone/bind', { phone, sms_code: smsCode })
  authState.user = data.user
  return data
}

/**
 * 获取配额信息
 */
export async function fetchQuota() {
  return await api.get('/user/quota')
}

/**
 * 退出登录
 */
export async function logout() {
  try {
    await api.post('/auth/logout', null, AUTH_REQUEST_CONFIG)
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

let loginPrompt = null

/**
 * 需要账号的交互入口。已登录返回 true；未登录时询问是否前往登录页，
 * 无论用户选择什么都返回 false，由调用方停止当前操作。
 */
export async function requireLogin(router, action = '此操作') {
  if (authState.user) return true

  if (!loginPrompt) {
    loginPrompt = ElMessageBox.confirm(
      `${action}需要登录账号，是否前往登录页面？`,
      '需要登录',
      {
        confirmButtonText: '前往登录',
        cancelButtonText: '继续浏览',
        showClose: false,
        closeOnClickModal: false,
        lockScroll: false,
        autofocus: false,
        customClass: 'login-confirm-box',
        cancelButtonClass: 'login-confirm-cancel',
        confirmButtonClass: 'login-confirm-primary',
      },
    ).then(() => true).catch(() => false).finally(() => {
      loginPrompt = null
    })
  }

  const shouldGo = await loginPrompt
  if (shouldGo && router.currentRoute.value.name !== 'Login') {
    await router.push({
      name: 'Login',
      query: { redirect: router.currentRoute.value.fullPath },
    })
  }
  return false
}
