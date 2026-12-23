/**
 * 生成的 SDK 的全局设置，由 main.tsx 引入一次。
 * 请求自动带上登录凭证；非 2xx 弹出提示并抛出异常。
 */

import { message } from 'antd'
import { client } from '@/client/client.gen'
import { authHeaders, checkSession } from '@/api/session'
import { useAuthStore } from '@/stores/authStore'
import { formatApiError } from '@/utils/errors'

client.setConfig({ baseUrl: '', throwOnError: true })

client.interceptors.request.use((request) => {
  if (new URL(request.url).pathname === '/api/auth/login') return request
  for (const [name, value] of Object.entries(authHeaders())) {
    if (!request.headers.has(name)) request.headers.set(name, value)
  }
  return request
})

client.interceptors.response.use(async (response) => {
  if (response.ok) return response
  await checkSession(response)
  const leaving = response.status === 401 && window.location.pathname !== '/login'
  if (!leaving && !useAuthStore.getState().user?.mustChangePassword) {
    message.error(await formatApiError(response))
  }
  return response
})
