/**
 * 登录态守卫。打开页面时向服务端核对一次账号，使角色调整和停用立即生效；
 * 核对失败由请求拦截器跳转到登录页。
 */

import { useEffect } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchCurrentUser } from '@/api/auth'
import { currentUserKey } from '@/api/queryKeys'
import { NewPasswordPage } from '@/routes/pages'
import { useAuthStore } from '@/stores/authStore'

export function RequireAuth() {
  const location = useLocation()
  const { ready, token, user, setUser } = useAuthStore()

  const { data: freshUser } = useQuery({
    queryKey: currentUserKey,
    queryFn: fetchCurrentUser,
    enabled: ready && Boolean(token),
    staleTime: 60_000,
    retry: false,
  })

  useEffect(() => {
    if (freshUser) setUser(freshUser)
  }, [freshUser, setUser])

  if (!token) {
    const back = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?back=${back}`} replace />
  }
  return user?.mustChangePassword ? <NewPasswordPage /> : <Outlet />
}
