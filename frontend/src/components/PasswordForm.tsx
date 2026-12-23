import { useState } from 'react'
import { Alert, Button, Form, Input } from 'antd'
import { api } from '@/api/workspace'
import { useAuthStore } from '@/stores/authStore'

interface Values {
  current: string
  next: string
  repeat: string
}

/** 修改自己的密码。成功后其他设备会被登出，当前页面换用新令牌。 */
export function PasswordForm({ onDone, submitText }: { onDone: () => void; submitText: string }) {
  const setToken = useAuthStore((s) => s.setToken)
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)

  async function submit({ current, next }: Values) {
    setSaving(true)
    setError(undefined)
    try {
      const { access_token } = await api<{ access_token: string }>('account/password', 'POST', {
        current_password: current,
        new_password: next,
      })
      setToken(access_token)
      onDone()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Form<Values> layout="vertical" size="large" requiredMark={false} onFinish={submit}>
      {error && <Alert type="error" title={error} style={{ marginBottom: 14, textAlign: 'left' }} />}
      <Form.Item name="current" label="当前密码" rules={[{ required: true, message: '请输入当前密码' }]}>
        <Input.Password autoComplete="current-password" />
      </Form.Item>
      <Form.Item
        name="next"
        label="新密码"
        rules={[{ required: true, min: 12, message: '至少 12 位' }]}
      >
        <Input.Password autoComplete="new-password" placeholder="至少 12 位" />
      </Form.Item>
      <Form.Item
        name="repeat"
        label="再次输入新密码"
        dependencies={['next']}
        rules={[
          { required: true, message: '请再次输入新密码' },
          ({ getFieldValue }) => ({
            validator: (_, value) =>
              !value || value === getFieldValue('next')
                ? Promise.resolve()
                : Promise.reject(new Error('两次输入的新密码不一致')),
          }),
        ]}
      >
        <Input.Password autoComplete="new-password" />
      </Form.Item>
      <Button type="primary" htmlType="submit" loading={saving} block>
        {submitText}
      </Button>
    </Form>
  )
}
