import { useEffect, useState } from 'react'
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
  Tooltip,
  Upload,
  message,
} from 'antd'
import type { TableProps, UploadProps, UploadFile } from 'antd'
import { InboxOutlined, ReloadOutlined, SearchOutlined, UploadOutlined } from '@ant-design/icons'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { deleteDocument, listDocuments, retryDocument, uploadDocument } from '@/client/sdk.gen'
import type { DocumentRead } from '@/client/types.gen'
import { DocStatus } from '@/components/DocStatus'
import { PermissionTagsField } from '@/components/PermissionTagsField'
import { StatRow } from '@/components/StatRow'
import { ACCEPTED, SUPPORTED_LABEL } from '@/utils/documentFile'
import { isTerminalStatus } from '@/utils/documentStatus'
import { formatSize } from '@/utils/format'
import { api, useLibraries } from '@/api/workspace'

type StatusFilter = DocumentRead['status'] | 'all'

const STATUS_OPTIONS: { label: string; value: StatusFilter }[] = [
  { label: '全部状态', value: 'all' },
  { label: '上传中', value: 'uploading' },
  { label: '解析中', value: 'parsing' },
  { label: '索引中', value: 'indexing' },
  { label: '可检索', value: 'ready' },
  { label: '处理失败', value: 'failed' },
]

// 与后端 DocumentService._DELETABLE_STATUSES 同步
const DELETABLE_STATUSES: ReadonlySet<DocumentRead['status']> = new Set([
  'ready',
  'failed',
  'uploading',
])

type FormatFilter = 'all' | 'pdf' | 'docx' | 'xlsx' | 'pptx' | 'txt' | 'md' | 'html'

const FORMAT_OPTIONS: { value: FormatFilter; label: string }[] = [
  { value: 'all', label: '全部类型' },
  { value: 'pdf', label: 'PDF' },
  { value: 'docx', label: 'Word' },
  { value: 'xlsx', label: '表格' },
  { value: 'pptx', label: 'PPT' },
  { value: 'txt', label: '纯文本' },
  { value: 'md', label: 'Markdown' },
  { value: 'html', label: '网页' },
]

const FILE_TYPES: Record<string, string> = {
  pdf: 'PDF',
  docx: 'Word',
  xlsx: 'Excel',
  csv: 'CSV',
  pptx: 'PPT',
  txt: '纯文本',
  md: 'Markdown',
  markdown: 'Markdown',
  html: '网页',
  htm: '网页',
}

function fileType(name: string): string {
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  return FILE_TYPES[ext] ?? ext.toUpperCase()
}

const MAX_FILES = 20

interface UploadFormValues {
  files: UploadFile[]
  permission_tags: string[]
}

export function DocumentsPage() {
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [formatFilter, setFormatFilter] = useState<FormatFilter>('all')
  const [searchText, setSearchText] = useState('')
  const [keyword, setKeyword] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [urlImportOpen, setUrlImportOpen] = useState(false)
  const queryClient = useQueryClient()
  const { edits: isAdmin, manages } = useLibraries()

  // 停止输入后再查询，并回到第一页
  useEffect(() => {
    const timer = setTimeout(() => {
      setKeyword(searchText.trim())
      setPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [searchText])

  const listQuery = useQuery({
    queryKey: ['documents', page, pageSize, statusFilter, formatFilter, keyword],
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const res = await listDocuments({
        query: {
          page,
          page_size: pageSize,
          status: statusFilter === 'all' ? undefined : statusFilter,
          format: formatFilter === 'all' ? undefined : formatFilter,
          q: keyword || undefined,
        },
      })
      return res.data!
    },
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data) return false
      const hasInflight = data.items.some(
        (d) =>
          !isTerminalStatus(d.status) ||
          ['pending', 'running'].includes(d.latest_task?.status ?? ''),
      )
      return hasInflight ? 3000 : false
    },
  })

  const invalidateList = () => queryClient.invalidateQueries({ queryKey: ['documents'] })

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
  })

  // 逐个上传，某一份失败不影响其余文件；失败原因由请求拦截器提示
  const uploadAll = async (files: File[], tags: string[]) => {
    let added = 0
    const existing: string[] = []
    for (const file of files) {
      try {
        const doc = await uploadMutation.mutateAsync({ file, tags })
        // 内容相同的文件会返回已有的文档
        if (doc.status === 'uploading') added += 1
        else existing.push(doc.name)
      } catch {
        continue
      }
      void invalidateList()
    }
    if (added) message.success(`${added} 份文档已上传，正在处理`)
    if (existing.length) {
      message.info(`内容与已有文档相同，没有重复上传：${existing.join('、')}`, 6)
    }
  }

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
      message.success(`外部文档「${doc.name}」已导入，正在处理`)
      setUrlImportOpen(false)
      invalidateList()
    },
    onError: (err) => message.error((err as Error).message || '导入失败'),
  })

  const columns: TableProps<DocumentRead>['columns'] = [
    {
      title: '文档名',
      dataIndex: 'name',
      width: 260,
      ellipsis: true,
      render: (name: string, record) => <Link to={`/documents/${record.id}`}>{name}</Link>,
    },
    {
      title: '类型',
      dataIndex: 'name',
      key: 'type',
      width: 100,
      render: fileType,
    },
    {
      title: '大小',
      dataIndex: 'size',
      width: 90,
      render: formatSize,
    },
    {
      title: '谁能看到',
      dataIndex: 'permission_tags',
      width: 130,
      render: (tags: string[]) =>
        tags.length === 0 ? <span className="obs-sec-note">全员</span> : tags.join('、'),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: DocumentRead['status']) => <DocStatus status={status} />,
    },
    {
      title: '版本',
      dataIndex: 'version',
      width: 64,
    },
    {
      title: '上传时间',
      dataIndex: 'created_at',
      width: 190,
      render: (value: string) =>
        new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }),
    },
  ]

  if (isAdmin) {
    columns.push({
      title: '',
      key: 'actions',
      width: 120,
      align: 'right',
      render: (_, record) => {
        const canDelete = DELETABLE_STATUSES.has(record.status)
        const canRetry = record.status === 'failed'
        return (
          <Space>
            {canRetry ? (
              <Button
                type="link"
                size="small"
                loading={retryMutation.isPending && retryMutation.variables === record.id}
                onClick={() => retryMutation.mutate(record.id)}
              >
                重试
              </Button>
            ) : null}
            {manages && (
              <Tooltip title={canDelete ? '' : '文档处理中，无法删除'}>
                <Popconfirm
                  title="确认删除该文档？"
                  description="文档内容、所有片段和原文件会一并删除，无法恢复。"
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
                    disabled={!canDelete}
                    loading={deleteMutation.isPending && deleteMutation.variables === record.id}
                  >
                    删除
                  </Button>
                </Popconfirm>
              </Tooltip>
            )}
          </Space>
        )
      },
    })
  }

  const counts = listQuery.data?.status_counts ?? {}
  const readyCount = counts.ready ?? 0
  const failedCount = counts.failed ?? 0
  const totalCount = Object.values(counts).reduce((sum, n) => sum + n, 0)
  const processingCount = totalCount - readyCount - failedCount

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>文档</h1>
          <span>
            {isAdmin ? '更新文档时，旧版本在新版本就绪前仍可检索。' : '你有权查看的文档。'}
          </span>
        </div>
        <Space wrap>
          {isAdmin ? (
            <>
              <Button
                type="primary"
                icon={<UploadOutlined />}
                onClick={() => setUploadOpen(true)}
                loading={uploadMutation.isPending}
              >
                上传文档
              </Button>
              <Button onClick={() => setUrlImportOpen(true)} loading={importUrlMutation.isPending}>
                从网址导入
              </Button>
            </>
          ) : null}
          <Button
            type="text"
            aria-label="刷新"
            icon={<ReloadOutlined />}
            onClick={() => listQuery.refetch()}
            loading={listQuery.isFetching}
          />
        </Space>
      </div>

      <StatRow
        items={[
          { label: '全部文档', value: totalCount },
          { label: '可检索', value: readyCount },
          { label: '处理中', value: processingCount },
          { label: '处理失败', value: failedCount, tone: failedCount > 0 ? 'bad' : undefined },
        ]}
      />

      <div className="obs-toolbar">
        <Input
          allowClear
          prefix={<SearchOutlined />}
          placeholder="搜索文档名"
          aria-label="搜索文档"
          maxLength={200}
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          style={{ width: 240 }}
        />
        <Select<FormatFilter>
          aria-label="按类型筛选"
          value={formatFilter}
          onChange={(value) => {
            setFormatFilter(value)
            setPage(1)
          }}
          options={FORMAT_OPTIONS}
          style={{ width: 130 }}
        />
        <Select<StatusFilter>
          aria-label="按状态筛选"
          value={statusFilter}
          onChange={(v) => {
            setStatusFilter(v)
            setPage(1)
          }}
          options={STATUS_OPTIONS}
          style={{ width: 130 }}
        />
      </div>

      <Table<DocumentRead>
        rowKey="id"
        loading={listQuery.isLoading}
        columns={columns}
        dataSource={listQuery.data?.items ?? []}
        scroll={{ x: 'max-content' }}
        pagination={{
          current: page,
          pageSize,
          total: listQuery.data?.total ?? 0,
          showSizeChanger: true,
          hideOnSinglePage: true,
          onChange: (nextPage, nextSize) => {
            setPage(nextPage)
            setPageSize(nextSize)
          },
        }}
      />

      {isAdmin ? (
        <>
          <UploadModal
            open={uploadOpen}
            onClose={() => setUploadOpen(false)}
            onUpload={uploadAll}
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
      title="从网址导入文档"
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
          label="网址"
          extra="支持公网上的 Markdown、网页和 PDF"
          rules={[
            { required: true, message: '请输入网址' },
            { type: 'url', message: '网址须以 http:// 或 https:// 开头' },
          ]}
        >
          <Input placeholder="https://example.com/policy.html" />
        </Form.Item>
        <Form.Item name="filename" label="文档名（可选）">
          <Input placeholder="留空则使用网址里的文件名" />
        </Form.Item>
        <Form.Item
          name="permission_tags"
          label="谁能看到"
          extra="留空则全员可见。填写标签后，只有带相同标签的角色能看到"
        >
          <PermissionTagsField placeholder="例如：人事、法务" />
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
  onUpload: (files: File[], tags: string[]) => Promise<void>
}) {
  const [form] = Form.useForm<UploadFormValues>()

  const uploadProps: UploadProps = {
    multiple: true,
    accept: ACCEPTED,
    maxCount: MAX_FILES,
    beforeUpload: () => false, // 点确定后再提交
  }

  const submit = ({ files, permission_tags }: UploadFormValues) => {
    void onUpload(
      files.map((f) => f.originFileObj as File),
      permission_tags ?? [],
    )
    form.resetFields()
    onClose()
  }

  return (
    <Modal
      title="上传文档"
      open={open}
      okText="上传"
      onCancel={() => {
        form.resetFields()
        onClose()
      }}
      onOk={() => form.submit()}
      destroyOnHidden
    >
      <Form<UploadFormValues> form={form} layout="vertical" onFinish={submit}>
        <Form.Item
          name="files"
          valuePropName="fileList"
          getValueFromEvent={(e) => (Array.isArray(e) ? e : e?.fileList)}
          rules={[{ required: true, message: '请选择文件' }]}
        >
          <Upload.Dragger {...uploadProps}>
            <InboxOutlined style={{ fontSize: 34, color: 'var(--obs-accent)' }} />
            <p style={{ margin: '10px 0 4px', fontSize: 15 }}>把文件拖到这里，或点击选择</p>
            <p className="obs-sec-note" style={{ margin: '0 24px' }}>
              {SUPPORTED_LABEL}，一次最多 {MAX_FILES} 份
            </p>
          </Upload.Dragger>
        </Form.Item>
        <Form.Item
          name="permission_tags"
          label="谁能看到"
          extra="留空则全员可见。填写标签后，只有带相同标签的角色能看到"
        >
          <PermissionTagsField placeholder="例如：人事、法务" />
        </Form.Item>
      </Form>
    </Modal>
  )
}
