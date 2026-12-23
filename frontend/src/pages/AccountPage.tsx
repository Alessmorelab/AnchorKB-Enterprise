import { useState } from 'react'
import { App, Button, Form, Input, Modal, Popconfirm, Segmented, Select, Skeleton } from 'antd'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiKeysKey, quotaKey } from '@/api/queryKeys'
import { createApiKey, getQuota, listApiKeys, revokeApiKey, revokeSessions } from '@/client/sdk.gen'
import type { ApiKeyCreated } from '@/client/types.gen'
import { PasswordForm } from '@/components/PasswordForm'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore, type ThemeMode } from '@/stores/themeStore'
import { formatTime } from '@/utils/format'

const THEMES: { label: string; value: ThemeMode }[] = [
  { label: '跟随系统', value: 'system' },
  { label: '浅色', value: 'light' },
  { label: '深色', value: 'dark' },
]

export function AccountPage() {
  const { message } = App.useApp()
  const { user, setToken } = useAuthStore()
  const { mode, setMode } = useThemeStore()
  const [changing, setChanging] = useState(false)

  const quota = useQuery({
    queryKey: quotaKey,
    queryFn: async () => (await getQuota()).data!,
  }).data

  const revoke = useMutation({
    mutationFn: async () => (await revokeSessions()).data!,
    onSuccess: ({ access_token }) => {
      setToken(access_token)
      message.success('其他设备已退出登录')
    },
  })

  const name = user?.displayName || user?.username || ''

  return (
    <div className="obs-settings">
      <div className="obs-profile">
        <span className="obs-avatar large">{name.slice(0, 1).toUpperCase()}</span>
        <div>
          <h1>{name}</h1>
          <p>
            {user?.username}
            {user?.roleNames.length ? `，${user.roleNames.join('、')}` : ''}
          </p>
        </div>
      </div>

      <div className="obs-group">
        <div className="obs-group-row">
          外观
          <Segmented<ThemeMode> options={THEMES} value={mode} onChange={setMode} />
        </div>
        <div className="obs-group-row">
          今天的提问
          <span className="obs-sec-note">
            {!quota ? '' : quota.daily_limit ? `${quota.used} / ${quota.daily_limit}` : '不限次数'}
          </span>
        </div>
      </div>

      <div className="obs-group-title">安全</div>
      <div className="obs-group">
        <div className="obs-group-row">
          <div>
            密码
            <small>修改后，其他设备需要重新登录</small>
          </div>
          <Button onClick={() => setChanging(true)}>修改密码</Button>
        </div>
        <div className="obs-group-row">
          <div>
            其他设备
            <small>在别的电脑上忘了退出，或怀疑有人用你的账号时使用</small>
          </div>
          <Popconfirm
            title="让其他设备都退出登录？"
            description="这台设备和 API 密钥不受影响。"
            okText="全部退出"
            onConfirm={() => revoke.mutate()}
          >
            <Button loading={revoke.isPending}>全部退出</Button>
          </Popconfirm>
        </div>
      </div>

      <ApiKeys />

      <Modal
        title="修改密码"
        open={changing}
        footer={null}
        width={420}
        destroyOnHidden
        onCancel={() => setChanging(false)}
      >
        <PasswordForm
          submitText="修改密码"
          onDone={() => {
            setChanging(false)
            message.success('密码已修改')
          }}
        />
      </Modal>
    </div>
  )
}

function ApiKeys() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState<ApiKeyCreated>()
  const [form] = Form.useForm<{ name: string; days: number }>()
  const keys = useQuery({ queryKey: apiKeysKey, queryFn: async () => (await listApiKeys()).data! })
  const refresh = () => queryClient.invalidateQueries({ queryKey: apiKeysKey })

  const create = useMutation({
    mutationFn: async ({ name, days }: { name: string; days: number }) =>
      (await createApiKey({ body: { name: name.trim(), expires_in_days: days || null } })).data!,
    onSuccess: (key) => {
      setCreating(false)
      setCreated(key)
      void refresh()
    },
  })
  const revoke = useMutation({
    mutationFn: (id: string) => revokeApiKey({ path: { key_id: id } }),
    onSuccess: () => {
      message.success('密钥已撤销')
      void refresh()
    },
  })

  const config = created
    ? JSON.stringify(
        {
          mcpServers: {
            anchorkb: {
              type: 'http',
              url: `${window.location.origin}/mcp/`,
              headers: { Authorization: `Bearer ${created.token}` },
            },
          },
        },
        null,
        2,
      )
    : ''

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      message.success('已复制')
    } catch {
      message.warning('浏览器不允许自动复制，请选中文字后手动复制')
    }
  }

  return (
    <>
      <div className="obs-group-title">API 密钥</div>
      <div className="obs-group">
        {keys.isLoading && <Skeleton active title={false} style={{ padding: '14px 0' }} />}
        {keys.data?.map((k) => (
          <div key={k.id} className="obs-group-row">
            <div>
              {k.name}
              <small>
                {k.prefix}…，
                {k.expires_at
                  ? new Date(k.expires_at) < new Date()
                    ? '已过期'
                    : `${formatTime(k.expires_at)} 到期`
                  : '长期有效'}
                ，{k.last_used_at ? `最近使用 ${formatTime(k.last_used_at)}` : '还没有使用过'}
              </small>
            </div>
            <Popconfirm
              title="撤销这个密钥？"
              description="正在使用它的程序会立即无法访问。"
              okText="撤销"
              okButtonProps={{ danger: true }}
              onConfirm={() => revoke.mutateAsync(k.id)}
            >
              <Button danger type="text">
                撤销
              </Button>
            </Popconfirm>
          </div>
        ))}
        <div className="obs-group-row">
          <Button
            type="link"
            style={{ padding: 0 }}
            onClick={() => {
              form.resetFields()
              setCreating(true)
            }}
          >
            新建密钥
          </Button>
        </div>
      </div>
      <p className="obs-group-note">
        让 Claude、Cursor 等支持 MCP 的工具，或你自己的程序访问知识库。密钥能看到的内容与你相同，不能用于管理操作。
      </p>

      <Modal
        title="新建密钥"
        open={creating}
        okText="创建"
        confirmLoading={create.isPending}
        onOk={() => form.submit()}
        onCancel={() => setCreating(false)}
        width={420}
      >
        <Form
          form={form}
          layout="vertical"
          requiredMark={false}
          initialValues={{ days: 90 }}
          onFinish={(v) => create.mutate(v)}
        >
          <Form.Item
            name="name"
            label="名称"
            rules={[{ required: true, whitespace: true, message: '写上用途，方便以后辨认' }]}
          >
            <Input maxLength={64} placeholder="例如：我的 Claude" />
          </Form.Item>
          <Form.Item name="days" label="有效期">
            <Select
              options={[
                { value: 30, label: '30 天' },
                { value: 90, label: '90 天' },
                { value: 365, label: '1 年' },
                { value: 0, label: '长期有效' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="保存好这个密钥"
        open={Boolean(created)}
        width={560}
        closable={false}
        mask={{ closable: false }}
        keyboard={false}
        footer={
          <Button type="primary" onClick={() => setCreated(undefined)}>
            已保存
          </Button>
        }
      >
        <p className="obs-sec-note">关闭后无法再次查看。丢失时请撤销并新建一个。</p>
        <div className="obs-code">{created?.token}</div>
        <Button type="link" style={{ padding: 0 }} onClick={() => copy(created?.token ?? '')}>
          复制密钥
        </Button>
        <p style={{ margin: '14px 0 8px' }}>在 MCP 客户端中使用：</p>
        <div className="obs-code">{config}</div>
        <Button type="link" style={{ padding: 0 }} onClick={() => copy(config)}>
          复制配置
        </Button>
      </Modal>
    </>
  )
}
