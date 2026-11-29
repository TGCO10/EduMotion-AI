import axios from 'axios'
import { useAuthStore } from '../store/authStore'

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1' })

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().token
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    // Let the login page show invalid-credentials errors instead of redirecting.
    const isLoginRequest = (err.config?.url || '').includes('/auth/login')
    if (err.response?.status === 401 && !isLoginRequest) {
      useAuthStore.getState().logout()
      window.location.href = '/login'
    }
    return Promise.reject(err)
  }
)

/** Turn FastAPI's string or validation-array `detail` into renderable text. */
export function getErrorMessage(err: unknown, fallback = 'Request failed. Please try again.'): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((item: { loc?: unknown[]; msg?: string }) => {
        const location = Array.isArray(item?.loc) ? `${item.loc.filter((p) => p !== 'body').join('.')}: ` : ''
        return location + (item?.msg || JSON.stringify(item))
      })
      .join('; ') || fallback
  }
  if (detail && typeof detail === 'object') return JSON.stringify(detail)
  return (err as { message?: string })?.message || fallback
}

export default api
