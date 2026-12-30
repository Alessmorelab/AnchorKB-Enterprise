import { Button } from 'antd'
import { useQueryClient } from '@tanstack/react-query'
import { Gate } from '@/components/Gate'
import { PasswordForm } from '@/components/PasswordForm'
import { useAuthStore } from '@/stores/authStore'

/** 管理员分配或重置过密码的账号，设置自己的密码后才能继续。 */
export function NewPasswordPage() {
  const { user, setUser, logout } = useAuthStore()
  const queryClient = useQueryClient()

  function finish() {
    if (user) setUser({ ...user, mustChangePassword: false })
    void queryClient.invalidateQueries()
  }

  return (
    <Gate title="设置你的密码">
      <p className="obs-gate-note" style={{ margin: '-14px 0 26px' }}>
        现在的密码由管理员设置。换成只有你知道的密码后即可开始使用。
      </p>
      <PasswordForm onDone={finish} submitText="保存并继续" />
      <p className="obs-gate-note">
        <Button type="link" style={{ padding: 0 }} onClick={logout}>
          换个账号登录
        </Button>
      </p>
    </Gate>
  )
}
