import { beforeEach, expect, it } from 'vitest'
import { useAuthStore } from '@/stores/authStore'
import { checkSession, safeBack } from './session'

const user = {
  id: 'u',
  username: 'u',
  displayName: 'U',
  permissionTags: [],
  isAdmin: false,
  roleNames: [],
  mustChangePassword: false,
}
beforeEach(() => useAuthStore.getState().setAuth('t', user))

it('登录后只跳回本站页面', () => {
  expect(safeBack('/documents?page=2')).toBe('/documents?page=2')
  for (const bad of [null, '', 'https://evil.test', '//evil.test', '/\\evil.test', 'javascript:0']) {
    expect(safeBack(bad)).toBe('/')
  }
})

it('服务端要求改密时标记账号，普通 403 不受影响', async () => {
  const reply = (code: string) => new Response(JSON.stringify({ code, message: '' }), { status: 403 })
  await checkSession(reply('permission_denied'))
  expect(useAuthStore.getState().user?.mustChangePassword).toBe(false)
  await checkSession(reply('password_change_required'))
  expect(useAuthStore.getState().user?.mustChangePassword).toBe(true)
  expect(useAuthStore.getState().token).toBe('t')
})
