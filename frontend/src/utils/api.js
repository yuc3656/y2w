import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  withCredentials: true,
})

// 请求拦截器
api.interceptors.request.use(
  (config) => config,
  (error) => Promise.reject(error)
)

// 响应拦截器
api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const msg = error.response?.data?.detail || error.message || '请求失败'

    // 401 未登录或登录过期，触发全局事件
    if (status === 401) {
      window.dispatchEvent(new CustomEvent('auth:unauthorized', { detail: msg }))
    }

    return Promise.reject(new Error(msg))
  }
)

export default api
