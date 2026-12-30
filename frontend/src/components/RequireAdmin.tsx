/**
 * admin 角色守卫。
 *
 * 套在 RequireAuth 内层使用：进入此组件时 token 必然存在，
 * 但仍需校验 isAdmin（普通用户直接访问 /users 等路径应被弹回首页）。
 */

import { Button } from 'antd'
import { Link, Outlet } from 'react-router-dom'
import { Lost } from '@/components/Lost'
import { useAuthStore } from '@/stores/authStore'

export function RequireAdmin() {
  const user = useAuthStore((s) => s.user)
  if (!user?.isAdmin) {
    return (
      <Lost
        title="只有管理员可以查看"
        action={
          <Link to="/">
            <Button type="primary">回到首页</Button>
          </Link>
        }
      />
    )
  }
  return <Outlet />
}
