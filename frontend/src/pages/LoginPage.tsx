/**
 * 登录页：独立于 BasicLayout，无侧栏 / 顶栏。
 *
 * 登录成功后回到 ?back= 指定的路径；缺失时回 /。
 */

import { useState } from 'react'
import { App as AntdApp, Button, Card, Form, Input, Typography } from 'antd'
import { LockOutlined, UserOutlined } from '@ant-design/icons'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { login } from '@/api/auth'
import { useAuthStore } from '@/stores/authStore'

interface LoginFormValues {
  username: string
  password: string
}

export function LoginPage() {
  const { message } = AntdApp.useApp()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const setAuth = useAuthStore((s) => s.setAuth)
  const [submitting, setSubmitting] = useState(false)

  async function onFinish(values: LoginFormValues) {
    setSubmitting(true)
    try {
      const result = await login(values.username, values.password)
      setAuth(result.token, result.user)
      message.success(`欢迎回来，${result.user.displayName}`)
      navigate(searchParams.get('back') || '/', { replace: true })
    } catch {
      // 拦截器已经弹过 message.error，这里只兜异常防止抛到 UI
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'grid',
        placeItems: 'center',
        background:
          'radial-gradient(circle at 20% 20%, rgba(16,185,129,0.12), transparent 45%), radial-gradient(circle at 80% 80%, rgba(59,130,246,0.14), transparent 45%), var(--obs-bg)',
        padding: 24,
      }}
    >
      <Card
        style={{
          width: 380,
          border: '1px solid var(--obs-border)',
          background: 'var(--obs-surface)',
        }}
      >
        <div style={{ textAlign: 'center', marginBottom: 24 }}>
          <div className="obs-brand-icon" style={{ width: 40, height: 40, fontSize: 20, margin: '0 auto 10px' }}>
            ⚓
          </div>
          <Typography.Title level={3} style={{ margin: 0 }}>
            企业级 AI 知识库
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
            暗黑观测台 · GraphRAG · LLM Wiki · PDF 原页溯源
          </Typography.Text>
        </div>
        <Form<LoginFormValues>
          layout="vertical"
          onFinish={onFinish}
          initialValues={{ username: '', password: '' }}
          autoComplete="off"
        >
          <Form.Item
            name="username"
            label="用户名"
            rules={[{ required: true, message: '请输入用户名' }]}
          >
            <Input prefix={<UserOutlined />} placeholder="用户名" autoFocus />
          </Form.Item>
          <Form.Item
            name="password"
            label="密码"
            rules={[{ required: true, message: '请输入密码' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="密码" />
          </Form.Item>
          <Form.Item style={{ marginBottom: 8 }}>
            <Button type="primary" htmlType="submit" loading={submitting} block>
              登录
            </Button>
          </Form.Item>
        </Form>
        <Typography.Paragraph
          type="secondary"
          style={{ marginTop: 8, marginBottom: 0, fontSize: 12, textAlign: 'center' }}
        >
          请使用管理员分配的账号登录
        </Typography.Paragraph>
      </Card>
    </div>
  )
}
