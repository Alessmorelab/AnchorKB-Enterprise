import { Button } from 'antd'
import { useQueryClient } from '@tanstack/react-query'
import { BrandMark } from '@/components/BrandMark'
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
    <div className="obs-login">
      <BrandMark size={56} />
      <h1>设置你的密码</h1>
      <p className="obs-login-sample" style={{ marginBottom: 32 }}>
        现在的密码由管理员设置。换成只有你知道的密码后即可开始使用。
      </p>
      <div className="obs-login-form">
        <PasswordForm onDone={finish} submitText="保存并继续" />
        <p className="obs-login-foot">
          <Button type="link" onClick={logout}>
            换个账号登录
          </Button>
        </p>
      </div>
    </div>
  )
}
