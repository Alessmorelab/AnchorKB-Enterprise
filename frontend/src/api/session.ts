/** 登录失效与强制改密的统一处理。SDK、api()、下载和流式问答共用。 */

import { getAuthToken, useAuthStore } from '@/stores/authStore'

export function authHeaders(): Record<string, string> {
  const token = getAuthToken()
  return {
    'X-KB-ID': sessionStorage.getItem('kb') || '1',
    ...(token && { Authorization: `Bearer ${token}` }),
  }
}

// 多个请求会同时返回 401，只跳转一次
let redirecting = false

export async function checkSession(response: Response): Promise<void> {
  if (response.status === 401 && window.location.pathname !== '/login') {
    useAuthStore.getState().logout()
    if (redirecting) return
    redirecting = true
    const back = window.location.pathname + window.location.search
    window.location.replace(`/login?back=${encodeURIComponent(back)}`)
  }
  if (response.status === 403) {
    const body = await response.clone().json().catch(() => null)
    if (body?.code === 'password_change_required') {
      useAuthStore.getState().requirePasswordChange()
    }
  }
}

/** 只跳转到本站路径，防止登录链接被用来把人带到外部网站。 */
export function safeBack(back: string | null): string {
  return back && /^\/(?![/\\])/.test(back) ? back : '/'
}
