/**
 * 用户管理页（admin）：列表 + 新建 + 改密 / 改状态 / 改角色 + 删除。
 */

import { useEffect, useState } from 'react'
import {
  App as AntdApp,
  Button,
  Checkbox,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
} from 'antd'
import { PlusOutlined, SearchOutlined } from '@ant-design/icons'
import type { RoleRead, UserCreate, UserRead } from '@/client/types.gen'
import {
  useAssignRolesMutation,
  useCreateUserMutation,
  useDeleteUserMutation,
  useUpdateUserMutation,
  useUsers,
} from '@/api/users'
import { useRoles } from '@/api/roles'
import { Person } from '@/components/Person'
import { useAuthStore } from '@/stores/authStore'
import { formatTime } from '@/utils/format'

interface CreateFormValues {
  username: string
  password: string
  display_name: string
  role_ids: string[]
  must_change_password: boolean
}

interface EditFormValues {
  display_name: string
  status: 'active' | 'disabled'
  password?: string
  role_ids: string[]
}

export function UsersPage() {
  const { message } = AntdApp.useApp()
  const currentUserId = useAuthStore((s) => s.user?.id)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [search, setSearch] = useState('')
  const [keyword, setKeyword] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => {
      setKeyword(search.trim())
      setPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [search])
  const { data, isLoading } = useUsers(page, pageSize, keyword)
  const { data: roles } = useRoles()
  const [createOpen, setCreateOpen] = useState(false)
  const [editTarget, setEditTarget] = useState<UserRead | null>(null)

  const deleteMutation = useDeleteUserMutation()

  const roleOptions =
    roles?.map((r: RoleRead) => ({
      label: r.description ? `${r.description}（${r.name}）` : r.name,
      value: r.id,
    })) ?? []

  const columns = [
    {
      title: '用户',
      dataIndex: 'display_name',
      key: 'display_name',
      render: (name: string, record: UserRead) => (
        <Person name={name || record.username} username={record.username} />
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (s: string, record: UserRead) => (
        <span
          className={`obs-status ${s !== 'active' ? '' : record.must_change_password ? 'warn' : 'ok'}`}
        >
          {s !== 'active' ? '已停用' : record.must_change_password ? '待设置密码' : '启用'}
        </span>
      ),
    },
    {
      title: '角色',
      dataIndex: 'roles',
      key: 'roles',
      render: (rs: RoleRead[]) =>
        rs.length === 0 ? (
          <span className="obs-sec-note">无</span>
        ) : (
          <span className="obs-tags">
            {rs.map((r) => (
              <span key={r.id} title={r.name}>
                {r.description || r.name}
              </span>
            ))}
          </span>
        ),
    },
    {
      title: '最近登录',
      dataIndex: 'last_login_at',
      key: 'last_login_at',
      render: (v: string | null) => formatTime(v, '从未登录'),
    },
    {
      title: '',
      key: 'actions',
      width: 150,
      align: 'right' as const,
      render: (_: unknown, record: UserRead) => (
        <Space>
          <Button
            type="link"
            size="small"
            onClick={() => setEditTarget(record)}
          >
            编辑
          </Button>
          <Popconfirm
            title="删除该用户？"
            description="账号和 API 密钥会被删除，无法恢复。只是暂停使用时，请改为停用。"
            okType="danger"
            disabled={record.id === currentUserId}
            onConfirm={async () => {
              try {
                await deleteMutation.mutateAsync(record.id)
                message.success('已删除')
              } catch {
                // 拦截器已处理
              }
            }}
          >
            <Button
              type="link"
              size="small"
              danger
              disabled={record.id === currentUserId}
            >
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>用户</h1>
          <span>账号由管理员创建。角色决定用户能看到哪些带权限标签的文档。</span>
        </div>
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={() => setCreateOpen(true)}
        >
          新建用户
        </Button>
      </div>
      <div className="obs-toolbar">
        <Input
          allowClear
          prefix={<SearchOutlined />}
          placeholder="搜索用户名或姓名"
          aria-label="搜索用户"
          maxLength={100}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ width: 240 }}
        />
      </div>

      <Table<UserRead>
        rowKey="id"
        loading={isLoading}
        columns={columns}
        scroll={{ x: 'max-content' }}
        dataSource={data?.items ?? []}
        pagination={{
          current: page,
          pageSize,
          total: data?.total ?? 0,
          showSizeChanger: true,
          hideOnSinglePage: true,
          onChange: (p, ps) => {
            setPage(p)
            setPageSize(ps)
          },
        }}
      />

      <CreateUserModal
        open={createOpen}
        roleOptions={roleOptions}
        onClose={() => setCreateOpen(false)}
      />
      <EditUserModal
        target={editTarget}
        roleOptions={roleOptions}
        onClose={() => setEditTarget(null)}
      />
    </div>
  )
}

function CreateUserModal({
  open,
  onClose,
  roleOptions,
}: {
  open: boolean
  onClose: () => void
  roleOptions: { label: string; value: string }[]
}) {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<CreateFormValues>()
  const mutation = useCreateUserMutation()

  async function onFinish(values: CreateFormValues) {
    try {
      const payload: UserCreate = {
        username: values.username,
        password: values.password,
        display_name: values.display_name,
        role_ids: values.role_ids,
        must_change_password: values.must_change_password,
      }
      await mutation.mutateAsync(payload)
      message.success('已创建用户')
      form.resetFields()
      onClose()
    } catch {
      // 拦截器处理
    }
  }

  return (
    <Modal
      title="新建用户"
      open={open}
      onCancel={onClose}
      onOk={() => form.submit()}
      confirmLoading={mutation.isPending}
      destroyOnHidden
    >
      <Form<CreateFormValues>
        form={form}
        layout="vertical"
        onFinish={onFinish}
        initialValues={{ role_ids: [], must_change_password: true }}
      >
        <Form.Item
          name="username"
          label="用户名"
          rules={[{ required: true, min: 2, message: '至少 2 个字符' }]}
        >
          <Input />
        </Form.Item>
        <Form.Item
          name="password"
          label="初始密码"
          rules={[{ required: true, min: 12, message: '至少 12 位' }]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Form.Item name="must_change_password" valuePropName="checked">
          <Checkbox>首次登录时必须换成自己的密码</Checkbox>
        </Form.Item>
        <Form.Item
          name="display_name"
          label="姓名"
          rules={[{ required: true, message: '请输入姓名' }]}
        >
          <Input />
        </Form.Item>
        <Form.Item name="role_ids" label="角色">
          <Select mode="multiple" options={roleOptions} placeholder="可多选" />
        </Form.Item>
      </Form>
    </Modal>
  )
}

function EditUserModal({
  target,
  onClose,
  roleOptions,
}: {
  target: UserRead | null
  onClose: () => void
  roleOptions: { label: string; value: string }[]
}) {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<EditFormValues>()
  const isSelf = useAuthStore((s) => s.user?.id === target?.id)
  const updateMutation = useUpdateUserMutation(target?.id ?? '')
  const assignMutation = useAssignRolesMutation(target?.id ?? '')

  const open = target !== null
  if (target && form.getFieldValue('display_name') === undefined) {
    form.setFieldsValue({
      display_name: target.display_name,
      status: target.status,
      password: '',
      role_ids: (target.roles ?? []).map((r) => r.id),
    })
  }

  async function onFinish(values: EditFormValues) {
    if (!target) return
    try {
      // 1) 基础字段；password 留空时不更新
      await updateMutation.mutateAsync({
        display_name: values.display_name,
        status: values.status,
        password: values.password ? values.password : null,
      })
      // 2) 角色单独 PUT，避免和 password 校验干扰
      await assignMutation.mutateAsync({ role_ids: values.role_ids })
      message.success('已保存')
      form.resetFields()
      onClose()
    } catch {
      // 拦截器处理
    }
  }

  return (
    <Modal
      title={target ? `编辑 ${target.username}` : '编辑用户'}
      open={open}
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={() => form.submit()}
      confirmLoading={updateMutation.isPending || assignMutation.isPending}
      destroyOnHidden
    >
      <Form<EditFormValues> form={form} layout="vertical" onFinish={onFinish}>
        <Form.Item
          name="display_name"
          label="姓名"
          rules={[{ required: true, message: '请输入姓名' }]}
        >
          <Input />
        </Form.Item>
        <Form.Item name="status" label="状态">
          <Select
            disabled={isSelf}
            options={[
              { label: '启用', value: 'active' },
              { label: '停用', value: 'disabled' },
            ]}
          />
        </Form.Item>
        {isSelf ? (
          <p className="obs-sec-note">修改自己的密码请到左下角的账号页面。</p>
        ) : (
          <Form.Item
            name="password"
            label="重置密码"
            extra="重置后，该用户的设备会全部退出，API 密钥失效，下次登录时须设置自己的密码"
            rules={[{ min: 12, message: '至少 12 位' }]}
          >
            <Input.Password autoComplete="new-password" placeholder="留空则不修改" />
          </Form.Item>
        )}
        <Form.Item name="role_ids" label="角色">
          <Select mode="multiple" options={roleOptions} placeholder="可多选" />
        </Form.Item>
      </Form>
    </Modal>
  )
}
