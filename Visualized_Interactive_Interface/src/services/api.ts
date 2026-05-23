import axios from 'axios'
import { useAuthStore } from '@/store/auth'
import router from '@/router'

const api = axios.create({
  baseURL: '/',
  timeout: 20000
})

api.interceptors.request.use((config) => {
  const auth = useAuthStore()
  if (auth.token) {
    config.headers = config.headers || {}
    config.headers['Authorization'] = `Bearer ${auth.token}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err?.response?.status === 401) {
      // 清理并跳登录
      const auth = useAuthStore()
      auth.logout()
      if (window.location.pathname.startsWith('/admin')) {
        const redirect = window.location.pathname + window.location.search
        // 使用前端路由跳转，避免向后端 GET /admin/login 触发 405 Method Not Allowed
        router.push({ path: '/admin/login', query: { redirect } })
      }
    }
    return Promise.reject(err)
  }
)

export default api

