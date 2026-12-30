/**
 * 角色管理页（admin）：列表 + 新建 + 编辑 + 删除。
 *
 * 内置角色 admin / user 不允许删除，由后端 RoleService 兜底；前端按 name 隐藏删除按钮以减少误触。
 */

import { useState } from 'react'
import {
  App as AntdApp,
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
} from 'antd'
import { PlusOutlined } from '@ant-design/icons'
import type { RoleRead } from '@/client/types.gen'
import {
  useCreateRoleMutation,
  useDeleteRoleMutation,
  useRoles,
  useUpdateRoleMutation,
} from '@/api/roles'
import { PermissionTagsField } from '@/components/PermissionTagsField'

const PROTECTED = new Set(['admin', 'user'])

interface FormValues {
  name: string
  description: string
  permission_tags: string[]
}

export function RolesPage() {
  const { message } = AntdApp.useApp()
  const { data: roles, isLoading } = useRoles()
  const [createOpen, setCreateOpen] = useState(false)
  const [editTarget, setEditTarget] = useState<RoleRead | null>(null)
  const deleteMutation = useDeleteRoleMutation()

  const columns = [
    {
      title: '角色',
      dataIndex: 'description',
      key: 'description',
      render: (description: string, record: RoleRead) => (
        <div className="obs-person">
          <div>
            <strong>{description || record.name}</strong>
            {description && <small>{record.name}</small>}
          </div>
        </div>
      ),
    },
    {
      title: '能看到的标签',
      dataIndex: 'permission_tags',
      key: 'permission_tags',
      render: (tags: string[]) =>
        tags.length === 0 ? (
          <span className="obs-sec-note">无，只能看全员可见的文档</span>
        ) : (
          <span className="obs-tags">
            {tags.map((t) => (
              <span key={t}>{t === '*' ? '全部文档' : t}</span>
            ))}
          </span>
        ),
    },
    {
      title: '',
      key: 'actions',
      width: 150,
      align: 'right' as const,
      render: (_: unknown, record: RoleRead) => (
        <Space>
          <Button
            type="link"
            size="small"
            onClick={() => setEditTarget(record)}
          >
            编辑
          </Button>
          <Popconfirm
            title="删除该角色？"
            okType="danger"
            disabled={PROTECTED.has(record.name)}
            onConfirm={async () => {
              try {
                await deleteMutation.mutateAsync(record.id)
                message.success('已删除')
              } catch {
                // 拦截器处理
              }
            }}
          >
            <Button
              type="link"
              size="small"
              danger
              disabled={PROTECTED.has(record.name)}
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
          <h1>角色</h1>
          <span>角色的权限标签与文档的标签相同时，该角色的用户才能看到那份文档。</span>
        </div>
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={() => setCreateOpen(true)}
        >
          新建角色
        </Button>
      </div>
      <Table<RoleRead>
        rowKey="id"
        loading={isLoading}
        columns={columns}
        scroll={{ x: 'max-content' }}
        dataSource={roles ?? []}
        pagination={false}
      />

      <CreateRoleModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
      />
      <EditRoleModal
        target={editTarget}
        onClose={() => setEditTarget(null)}
      />
    </div>
  )
}

function CreateRoleModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<FormValues>()
  const mutation = useCreateRoleMutation()

  async function onFinish(values: FormValues) {
    try {
      await mutation.mutateAsync({
        name: values.name,
        description: values.description ?? '',
        permission_tags: values.permission_tags ?? [],
      })
      message.success('已创建')
      form.resetFields()
      onClose()
    } catch {
      // 拦截器处理
    }
  }

  return (
    <Modal
      title="新建角色"
      open={open}
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={() => form.submit()}
      confirmLoading={mutation.isPending}
      destroyOnHidden
    >
      <Form<FormValues>
        form={form}
        layout="vertical"
        onFinish={onFinish}
        initialValues={{ name: '', description: '', permission_tags: [] }}
      >
        <Form.Item
          name="name"
          label="名称"
          rules={[{ required: true }]}
          extra="英文或拼音，例如 hr、sales。创建后不能修改"
        >
          <Input />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <Input />
        </Form.Item>
        <Form.Item
          name="permission_tags"
          label="权限标签"
          extra="文档带有其中任何一个标签，这个角色就能看到。留空则只能看全员可见的文档"
        >
          <PermissionTagsField />
        </Form.Item>
      </Form>
    </Modal>
  )
}

function EditRoleModal({
  target,
  onClose,
}: {
  target: RoleRead | null
  onClose: () => void
}) {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<FormValues>()
  const mutation = useUpdateRoleMutation(target?.id ?? '')

  const open = target !== null
  if (target && form.getFieldValue('name') === undefined) {
    form.setFieldsValue({
      name: target.name,
      description: target.description,
      permission_tags: target.permission_tags ?? [],
    })
  }

  async function onFinish(values: FormValues) {
    if (!target) return
    try {
      await mutation.mutateAsync({
        description: values.description ?? '',
        permission_tags: values.permission_tags ?? [],
      })
      message.success('已保存')
      form.resetFields()
      onClose()
    } catch {
      // 拦截器处理
    }
  }

  return (
    <Modal
      title={target ? `编辑角色 - ${target.name}` : '编辑角色'}
      open={open}
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={() => form.submit()}
      confirmLoading={mutation.isPending}
      destroyOnHidden
    >
      <Form<FormValues> form={form} layout="vertical" onFinish={onFinish}>
        <Form.Item name="name" label="名称（不可改）">
          <Input disabled />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <Input />
        </Form.Item>
        <Form.Item name="permission_tags" label="权限标签">
          <PermissionTagsField />
        </Form.Item>
      </Form>
    </Modal>
  )
}
