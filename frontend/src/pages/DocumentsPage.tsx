import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Upload,
  message,
} from 'antd'
import type { TableProps, UploadProps, UploadFile } from 'antd'
import {
  DeleteOutlined,
  GlobalOutlined,
  InboxOutlined,
  ReloadOutlined,
  RedoOutlined,
} from '@ant-design/icons'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  deleteDocument,
  listDocuments,
  retryDocument,
  uploadDocument,
} from '@/client/sdk.gen'
import type { DocumentRead } from '@/client/types.gen'
import { PermissionTagsField } from '@/components/PermissionTagsField'
import {
  getStatusColor,
  getStatusLabel,
  isTerminalStatus,
} from '@/utils/documentStatus'
import { api, useLibraries } from '@/api/workspace'

const ACCEPTED = '.pdf,.docx,.md,.markdown,.html,.htm'

type StatusFilter = DocumentRead['status'] | 'all'

const STATUS_OPTIONS: { label: string; value: StatusFilter }[] = [
  { label: '全部状态', value: 'all' },
  { label: '上传中', value: 'uploading' },
  { label: '解析中', value: 'parsing' },
  { label: '索引中', value: 'indexing' },
  { label: '已就绪', value: 'ready' },
  { label: '失败', value: 'failed' },
]

// 与后端 DocumentService._DELETABLE_STATUSES 同步
const DELETABLE_STATUSES: ReadonlySet<DocumentRead['status']> = new Set([
  'ready',
  'failed',
  'uploading',
])

function formatSize(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(2)} MB`
}

interface UploadFormValues {
  files: UploadFile[]
  permission_tags: string[]
}

export function DocumentsPage() {
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [formatFilter, setFormatFilter] = useState<'all' | 'pdf' | 'md' | 'docx' | 'html'>('all')
  const [searchText, setSearchText] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [urlImportOpen, setUrlImportOpen] = useState(false)
  const queryClient = useQueryClient()
  const {edits:isAdmin,manages}=useLibraries()

  const listQuery = useQuery({
    queryKey: ['documents', page, pageSize, statusFilter],
    queryFn: async () => {
      const res = await listDocuments({
        query: {
          page,
          page_size: pageSize,
          status: statusFilter === 'all' ? undefined : statusFilter,
        },
      })
      return res.data!
    },
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data) return false
      const hasInflight = data.items.some((d) => !isTerminalStatus(d.status)||['pending','running'].includes(d.latest_task?.status??''))
      return hasInflight ? 3000 : false
    },
  })

  const invalidateList = () =>
    queryClient.invalidateQueries({ queryKey: ['documents'] })

  const uploadMutation = useMutation({
    mutationFn: async ({ file, tags }: { file: File; tags: string[] }) => {
      const res = await uploadDocument({
        body: {
          file,
          permission_tags: tags.length > 0 ? JSON.stringify(tags) : null,
        },
      })
      return res.data!
    },
    onSuccess: (doc) => {
      message.success(`${doc.name} 已提交，后台处理中`)
      invalidateList()
    },
  })

  const retryMutation = useMutation({
    mutationFn: async (id: string) => {
      const res = await retryDocument({ path: { document_id: id } })
      return res.data!
    },
    onSuccess: () => {
      message.success('已重新提交解析')
      invalidateList()
    },
  })

  const deleteMutation = useMutation({
    mutationFn: async (id: string) => {
      await deleteDocument({ path: { document_id: id } })
      return id
    },
    onSuccess: () => {
      message.success('文档已删除')
      invalidateList()
    },
  })

  const importUrlMutation = useMutation({
    mutationFn: (payload: { url: string; filename?: string; permission_tags: string[] }) =>
      api<DocumentRead>('documents/import-url', 'POST', payload),
    onSuccess: (doc) => {
      message.success(`外部文档「${doc.name}」已抓取并提交编译`)
      setUrlImportOpen(false)
      invalidateList()
    },
    onError: (err) => message.error((err as Error).message || '抓取外部文档失败'),
  })

  const columns: TableProps<DocumentRead>['columns'] = [
    {
      title: '文档名',
      dataIndex: 'name',
      width: 280,
      ellipsis: true,
      render: (name: string, record) => <Link to={`/documents/${record.id}`}>{name}</Link>,
    },
    {
      title: '类型',
      dataIndex: 'mime_type',
      width: 220,
      ellipsis: true,
    },
    {
      title: '大小',
      dataIndex: 'size',
      width: 110,
      render: formatSize,
    },
    {
      title: '权限标签',
      dataIndex: 'permission_tags',
      width: 200,
      render: (tags: string[]) =>
        tags.length === 0 ? (
          <Tag>公开</Tag>
        ) : (
          <Space size={4} wrap>
            {tags.map((t) => (
              <Tag color={t === '*' ? 'gold' : 'blue'} key={t}>
                {t}
              </Tag>
            ))}
          </Space>
        ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: DocumentRead['status']) => (
        <Tag color={getStatusColor(status)}>{getStatusLabel(status)}</Tag>
      ),
    },
    {
      title: '版本',
      dataIndex: 'version',
      width: 80,
      render: (version: number) => <Tag color="purple">v{version}</Tag>,
    },
    {
      title: '上传时间',
      dataIndex: 'created_at',
      width: 200,
      render: (value: string) => new Date(value).toLocaleString('zh-CN'),
    },
  ]

  if (isAdmin) {
    columns.push({
      title: '操作',
      key: 'actions',
      width: 180,
      render: (_, record) => {
        const canDelete = DELETABLE_STATUSES.has(record.status)
        const canRetry = record.status === 'failed'
        return (
          <Space>
            {canRetry ? (
              <Button
                type="link"
                size="small"
                icon={<RedoOutlined />}
                loading={retryMutation.isPending && retryMutation.variables === record.id}
                onClick={() => retryMutation.mutate(record.id)}
              >
                重试
              </Button>
            ) : null}
            {manages&&<Tooltip title={canDelete ? '' : '文档处理中，无法删除'}>
              <Popconfirm
                title="确认删除该文档？"
                description="将同时删除文档内容、所有切片以及云端原文件，无法恢复。"
                okText="删除"
                okButtonProps={{ danger: true }}
                cancelText="取消"
                disabled={!canDelete}
                onConfirm={() => deleteMutation.mutate(record.id)}
              >
                <Button
                  type="link"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  disabled={!canDelete}
                  loading={
                    deleteMutation.isPending && deleteMutation.variables === record.id
                  }
                >
                  删除
                </Button>
              </Popconfirm>
            </Tooltip>}
          </Space>
        )
      },
    })
  }

  const allItems = listQuery.data?.items ?? []
  const filteredItems = allItems.filter((doc) => {
    if (searchText.trim() && !doc.name.toLowerCase().includes(searchText.trim().toLowerCase())) {
      return false
    }
    if (formatFilter === 'all') return true
    const lower = doc.name.toLowerCase()
    if (formatFilter === 'md') return lower.endsWith('.md') || lower.endsWith('.markdown')
    if (formatFilter === 'html') return lower.endsWith('.html') || lower.endsWith('.htm')
    return lower.endsWith('.' + formatFilter)
  })
  const readyCount = allItems.filter((d) => d.status === 'ready').length
  const processingCount = allItems.filter((d) => !isTerminalStatus(d.status)).length
  const failedCount = allItems.filter((d) => d.status === 'failed').length

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>知识库文档</h1>
          <span>
            {isAdmin
              ? '支持 PDF、DOCX、Markdown、HTML 多格式解析、版本原子切换与部门权限标签隔离'
              : '展示当前有权限访问的文档列表'}
          </span>
        </div>
        <Space wrap>
          {isAdmin ? (
            <>
              <Button
                type="primary"
                icon={<InboxOutlined />}
                onClick={() => setUploadOpen(true)}
                loading={uploadMutation.isPending}
              >
                上传文档
              </Button>
              <Button
                icon={<GlobalOutlined />}
                onClick={() => setUrlImportOpen(true)}
                loading={importUrlMutation.isPending}
              >
                外部 URL 同步
              </Button>
            </>
          ) : null}
          <Button
            icon={<ReloadOutlined />}
            onClick={() => listQuery.refetch()}
            loading={listQuery.isFetching}
          >
            刷新状态
          </Button>
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 12, marginBottom: 14 }}>
        {[
          { label: '库内文档总数', value: listQuery.data?.total ?? 0, color: 'var(--obs-text-strong)' },
          { label: '已编译就绪', value: readyCount, color: 'var(--obs-emerald)' },
          { label: '排队 / 编译中', value: processingCount, color: '#60a5fa' },
          { label: '解析 / 编译异常', value: failedCount, color: failedCount > 0 ? 'var(--obs-red)' : 'var(--obs-muted)' },
        ].map((card) => (
          <div key={card.label} className="obs-card" style={{ padding: '12px 16px' }}>
            <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>{card.label}</div>
            <div style={{ fontSize: 24, fontWeight: 700, color: card.color }}>{card.value}</div>
          </div>
        ))}
      </div>

      <div className="obs-card">
        <Space style={{ marginBottom: 14, width: '100%', justifyContent: 'space-between' }} wrap>
          <Space wrap>
            <input
              placeholder="搜索文档名称或后缀"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              style={{
                background: 'var(--obs-surface-2)',
                border: '1px solid var(--obs-border)',
                color: 'var(--obs-text)',
                borderRadius: 8,
                padding: '5px 12px',
                fontSize: 13,
                width: 220,
              }}
            />
            {(['all', 'pdf', 'md', 'docx', 'html'] as const).map((fmt) => (
              <Button
                key={fmt}
                size="small"
                type={formatFilter === fmt ? 'primary' : 'default'}
                onClick={() => {
                  setFormatFilter(fmt)
                  setPage(1)
                }}
              >
                {fmt === 'all' ? '全部格式' : fmt.toUpperCase()}
              </Button>
            ))}
          </Space>
          <Select<StatusFilter>
            value={statusFilter}
            onChange={(v) => {
              setStatusFilter(v)
              setPage(1)
            }}
            options={STATUS_OPTIONS}
            style={{ width: 136 }}
          />
        </Space>

        <Table<DocumentRead>
          rowKey="id"
          loading={listQuery.isLoading}
          columns={columns}
          dataSource={filteredItems}
          scroll={{ x: 'max-content' }}
          pagination={{
            current: page,
            pageSize,
            total: listQuery.data?.total ?? 0,
            showSizeChanger: true,
            onChange: (nextPage, nextSize) => {
              setPage(nextPage)
              setPageSize(nextSize)
            },
          }}
        />
      </div>

      {isAdmin ? (
        <>
          <UploadModal
            open={uploadOpen}
            onClose={() => setUploadOpen(false)}
            onUpload={(file, tags) => uploadMutation.mutate({ file, tags })}
          />
          <ImportUrlModal
            open={urlImportOpen}
            loading={importUrlMutation.isPending}
            onClose={() => setUrlImportOpen(false)}
            onSubmit={(payload) => importUrlMutation.mutate(payload)}
          />
        </>
      ) : null}
    </div>
  )
}

function ImportUrlModal({
  open,
  loading,
  onClose,
  onSubmit,
}: {
  open: boolean
  loading: boolean
  onClose: () => void
  onSubmit: (payload: { url: string; filename?: string; permission_tags: string[] }) => void
}) {
  const [form] = Form.useForm<{ url: string; filename?: string; permission_tags?: string[] }>()
  return (
    <Modal
      title="外部数据源 URL 同步（Markdown / HTML / PDF）"
      open={open}
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={() => form.submit()}
      confirmLoading={loading}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={(values) =>
          onSubmit({
            url: values.url.trim(),
            filename: values.filename?.trim() || undefined,
            permission_tags: values.permission_tags ?? [],
          })
        }
      >
        <Form.Item
          name="url"
          label="文档链接（支持 GitHub Raw / 在线手册 / 公网 PDF）"
          rules={[
            { required: true, message: '请输入外部文档 URL' },
            { type: 'url', message: '请输入合法的 http/https 链接' },
          ]}
        >
          <Input placeholder="https://raw.githubusercontent.com/.../policy.md" />
        </Form.Item>
        <Form.Item name="filename" label="自定义文档名称（可选）">
          <Input placeholder="留空将自动从链接推导文件名" />
        </Form.Item>
        <Form.Item
          name="permission_tags"
          label="权限标签"
          extra="留空视为公开；填入后仅拥有匹配标签的角色可见"
        >
          <PermissionTagsField placeholder='例如：rd、legal、"public"' />
        </Form.Item>
      </Form>
    </Modal>
  )
}

function UploadModal({
  open,
  onClose,
  onUpload,
}: {
  open: boolean
  onClose: () => void
  onUpload: (file: File, tags: string[]) => void
}) {
  const [form] = Form.useForm<UploadFormValues>()

  const uploadProps: UploadProps = {
    multiple: false,
    accept: ACCEPTED,
    maxCount: 1,
    beforeUpload: () => false, // 用 form 控制提交
  }

  const handleOk = async () => {
    try {
      const values = await form.validateFields()
      const file = values.files?.[0]?.originFileObj as File | undefined
      if (!file) {
        message.error('请先选择文件')
        return
      }
      onUpload(file, values.permission_tags ?? [])
      form.resetFields()
      onClose()
    } catch {
      // form 自身的校验错误会高亮，不需要 message
    }
  }

  return (
    <Modal
      title="上传文档"
      open={open}
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={handleOk}
      destroyOnHidden
    >
      <Form<UploadFormValues> form={form} layout="vertical">
        <Form.Item
          name="files"
          label="选择文件"
          valuePropName="fileList"
          getValueFromEvent={(e) => (Array.isArray(e) ? e : e?.fileList)}
          rules={[{ required: true, message: '请选择文件' }]}
        >
          <Upload {...uploadProps}>
            <Button icon={<InboxOutlined />}>点击选择文件</Button>
          </Upload>
        </Form.Item>
        <Form.Item
          name="permission_tags"
          label="权限标签"
          extra="留空视为公开（所有登录用户可见）；填入后仅拥有匹配标签的角色可见"
        >
          <PermissionTagsField placeholder='例如：hr、sales、"public"' />
        </Form.Item>
      </Form>
    </Modal>
  )
}
