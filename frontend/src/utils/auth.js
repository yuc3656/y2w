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
export async function phoneLogin(phone, smsCode, captchaVerifyParam) {
  const data = await api.post('/auth/login/phone', {
    phone,
    sms_code: smsCode,
    captcha_verify_param: captchaVerifyParam || '',
  })
  authState.user = data.user
  return data
}

export async function guestLogin(captchaVerifyParam) {
  const data = await api.post('/auth/guest', {
    captcha_verify_param: captchaVerifyParam || '',
  })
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
  })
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
  })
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
  })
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
