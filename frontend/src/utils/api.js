import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  withCredentials: true,
  accountVersion: 0, // Axios 在发请求时复制到 config，仅用于本地判断响应归属
})

// 响应拦截器
api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const detail = error.response?.data?.detail
    const msg = (typeof detail === 'object' ? detail?.message : detail) || error.message || '请求失败'

    // 旧账号的请求可能在下一次登录后才返回 401，不能注销新的会话。
    if (status === 401 && !error.config?.skipAuthPrompt && error.config?.accountVersion === api.defaults.accountVersion) {
      window.dispatchEvent(new CustomEvent('auth:unauthorized', { detail: msg }))
    }

    const apiError = new Error(msg)
    apiError.status = status
    apiError.code = error.response?.data?.code || (typeof detail === 'object' ? detail?.code : undefined)
    apiError.data = error.response?.data
    return Promise.reject(apiError)
  }
)

export default api
