import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  withCredentials: true,
})

// 响应拦截器
api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const detail = error.response?.data?.detail
    const msg = (typeof detail === 'object' ? detail?.message : detail) || error.message || '请求失败'

    // 401 未登录或登录过期，触发全局事件
    if (status === 401 && !error.config?.skipAuthPrompt) {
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
