import { useState } from 'react'
import { Button, Form, Input } from 'antd'
import { Navigate, useSearchParams } from 'react-router-dom'
import { login } from '@/api/auth'
import { safeBack } from '@/api/session'
import { Gate } from '@/components/Gate'
import { useAuthStore } from '@/stores/authStore'

interface LoginFormValues {
  username: string
  password: string
}

export function LoginPage() {
  const [searchParams] = useSearchParams()
  const { token, setAuth } = useAuthStore()
  const [submitting, setSubmitting] = useState(false)

  if (token) return <Navigate to={safeBack(searchParams.get('back'))} replace />

  async function onFinish(values: LoginFormValues) {
    setSubmitting(true)
    try {
      const result = await login(values.username.trim(), values.password)
      setAuth(result.token, result.user)
    } catch {
      // 失败原因已由请求拦截器提示
      setSubmitting(false)
    }
  }

  return (
    <Gate title="登录 AnchorKB">
      <Form<LoginFormValues> size="large" layout="vertical" onFinish={onFinish}>
        <Form.Item
          name="username"
          label="用户名"
          rules={[{ required: true, message: '请输入用户名' }]}
          required={false}
        >
          <Input autoComplete="username" autoFocus />
        </Form.Item>
        <Form.Item
          name="password"
          label="密码"
          rules={[{ required: true, message: '请输入密码' }]}
          required={false}
        >
          <Input.Password autoComplete="current-password" />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={submitting} block>
          登录
        </Button>
      </Form>
      <p className="obs-gate-note">账号由管理员分配。忘记密码请联系管理员重置。</p>
    </Gate>
  )
}
