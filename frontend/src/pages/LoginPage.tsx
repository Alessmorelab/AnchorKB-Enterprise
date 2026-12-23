import { useState } from 'react'
import { Button, Form, Input } from 'antd'
import { Navigate, useSearchParams } from 'react-router-dom'
import { login } from '@/api/auth'
import { safeBack } from '@/api/session'
import { BrandMark } from '@/components/BrandMark'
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
    <div className="obs-login">
      <BrandMark size={56} />
      <h1>每句回答，都有出处。</h1>
      <p className="obs-login-sample">
        设备借用须提前一个工作日登记。<mark>单次借用最长七天，到期须归还。</mark>
        确需续借的，应在到期前重新申请。
      </p>
      <div className="obs-login-form">
        <Form<LoginFormValues> size="large" onFinish={onFinish}>
          <Form.Item name="username" rules={[{ required: true, message: '请输入用户名' }]}>
            <Input autoComplete="username" aria-label="用户名" placeholder="用户名" autoFocus />
          </Form.Item>
          <Form.Item name="password" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password autoComplete="current-password" aria-label="密码" placeholder="密码" />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={submitting} block>
            登录
          </Button>
        </Form>
        <p className="obs-login-foot">账号由管理员分配。忘记密码请联系管理员重置。</p>
      </div>
    </div>
  )
}
