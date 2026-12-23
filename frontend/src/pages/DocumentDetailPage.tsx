import { Versions } from '@/components/Versions'
import { EvidenceButton } from '@/components/Evidence'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  Alert,
  Button,
  Empty,
  Form,
  Input,
  Modal,
  Pagination,
  Popconfirm,
  Progress,
  Skeleton,
  Space,
  message,
} from 'antd'
import {
  CloudUploadOutlined,
  DeleteOutlined,
  DownloadOutlined,
  EditOutlined,
  EyeOutlined,
  RedoOutlined,
  SearchOutlined,
} from '@ant-design/icons'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { gfmComponents } from '@/components/markdownComponents'
import {
  deleteDocument,
  getDocument,
  getDocumentChunk,
  listDocumentChunks,
  reindexDocument,
  retryDocument,
  updateDocumentPermissionTags,
} from '@/client/sdk.gen'
import type {
  DocumentChunkDetail,
  DocumentChunkRead,
  DocumentRead,
  IngestionTaskRead,
} from '@/client/types.gen'
import { DocStatus } from '@/components/DocStatus'
import { PermissionTagsField } from '@/components/PermissionTagsField'
import { formatSize } from '@/utils/format'
import { getStatusLabel, isTerminalStatus } from '@/utils/documentStatus'
import {
  ACCEPTED,
  fetchDocumentFile,
  canPreviewInline,
  isHtmlMime,
  isPdfMime,
} from '@/utils/documentFile'
import { api, download, useLibraries } from '@/api/workspace'

const CHUNK_PAGE_SIZE = 20

const DELETABLE_STATUSES: ReadonlySet<DocumentRead['status']> = new Set([
  'ready',
  'failed',
  'uploading',
])

function TextPreview({ file, html }: { file: Blob; html: boolean }) {
  const [content, setContent] = useState<string | null>(null)
  useEffect(() => {
    let current = true
    file.text().then((text) => {
      if (current) setContent(text)
    })
    return () => {
      current = false
    }
  }, [file])
  if (content === null) return <Skeleton active />
  if (html)
    return (
      <iframe
        title="HTML 原文"
        sandbox=""
        referrerPolicy="no-referrer"
        srcDoc={`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">${content}`}
        style={{ width: '100%', height: 600, border: 0 }}
      />
    )
  return (
    <div style={{ padding: 16, maxHeight: 600, overflow: 'auto' }}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={gfmComponents}>
        {content}
      </ReactMarkdown>
    </div>
  )
}

export function DocumentDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { edits: isAdmin, manages } = useLibraries()

  const [chunkPage, setChunkPage] = useState(1)
  const [chunkSearch, setChunkSearch] = useState('')
  const [activeChunkId, setActiveChunkId] = useState<string | null>(null)
  const [tagsModalOpen, setTagsModalOpen] = useState(false)

  const docQuery = useQuery({
    queryKey: ['documents', 'detail', id],
    queryFn: async () => {
      const res = await getDocument({ path: { document_id: id } })
      return res.data!
    },
    enabled: !!id,
    refetchInterval: (q) => {
      const data = q.state.data
      if (!data) return false
      if (['running', 'pending'].includes(data.latest_task?.status ?? '')) return 1500
      return isTerminalStatus(data.status) ? false : 3000
    },
  })

  const doc = docQuery.data

  const chunksQuery = useQuery({
    queryKey: ['documents', 'detail', id, 'chunks', doc?.version, chunkPage],
    queryFn: async () => {
      const res = await listDocumentChunks({
        path: { document_id: id },
        query: { page: chunkPage, page_size: CHUNK_PAGE_SIZE },
      })
      return res.data!
    },
    enabled: !!id && doc?.status === 'ready',
  })

  const chunkDetailQuery = useQuery({
    queryKey: ['documents', 'detail', id, 'chunk', activeChunkId],
    queryFn: async () => {
      const res = await getDocumentChunk({
        path: { document_id: id, chunk_id: activeChunkId! },
      })
      return res.data!
    },
    enabled: !!activeChunkId,
  })

  const retryMutation = useMutation({
    mutationFn: async () => {
      const res = await retryDocument({ path: { document_id: id } })
      return res.data!
    },
    onSuccess: () => {
      message.success('已重新提交解析')
      queryClient.invalidateQueries({ queryKey: ['documents'] })
    },
  })

  const reindexMutation = useMutation({
    mutationFn: async (file: File) => {
      const res = await reindexDocument({
        path: { document_id: id },
        body: { file },
      })
      return res.data!
    },
    onSuccess: () => {
      message.success('已提交重新索引，正在解析与增量更新')
      queryClient.invalidateQueries({ queryKey: ['documents'] })
    },
  })

  const reindexInputRef = useRef<HTMLInputElement>(null)
  const onPickReindexFile: React.ChangeEventHandler<HTMLInputElement> = (e) => {
    const file = e.target.files?.[0]
    if (file) {
      reindexMutation.mutate(file)
    }
    // 清空 input，让相同文件名也能再次触发 onChange
    e.target.value = ''
  }

  const deleteMutation = useMutation({
    mutationFn: async () => {
      await deleteDocument({ path: { document_id: id } })
    },
    onSuccess: () => {
      message.success('文档已删除')
      queryClient.invalidateQueries({ queryKey: ['documents'] })
      navigate('/documents')
    },
  })

  const tagsMutation = useMutation({
    mutationFn: async (tags: string[]) => {
      const res = await updateDocumentPermissionTags({
        path: { document_id: id },
        body: { permission_tags: tags },
      })
      return res.data!
    },
    onSuccess: () => {
      message.success('权限标签已更新')
      queryClient.invalidateQueries({ queryKey: ['documents'] })
      setTagsModalOpen(false)
    },
  })

  const updateChunkMutation = useMutation({
    mutationFn: ({
      chunkId,
      content,
      section_path,
    }: {
      chunkId: string
      content: string
      section_path: string | null
    }) =>
      api<DocumentChunkDetail>(`documents/${id}/chunks/${chunkId}`, 'PATCH', {
        content,
        section_path,
      }),
    onSuccess: () => {
      message.success('已保存，检索内容已更新')
      queryClient.invalidateQueries({ queryKey: ['documents', 'detail', id] })
    },
    onError: (err) => message.error((err as Error).message || '保存失败'),
  })

  const deleteChunkMutation = useMutation({
    mutationFn: (chunkId: string) => api(`documents/${id}/chunks/${chunkId}`, 'DELETE'),
    onSuccess: (_, chunkId) => {
      message.success('片段已删除')
      if (activeChunkId === chunkId) setActiveChunkId(null)
      queryClient.invalidateQueries({ queryKey: ['documents', 'detail', id] })
    },
    onError: (err) => message.error((err as Error).message || '删除失败'),
  })

  // 单独请求下载接口，这样会记入操作日志
  const downloadMutation = useMutation({
    mutationFn: (name: string) => download(`documents/${id}/file?download=1`, name),
    onError: (err) => message.error((err as Error).message),
  })

  const canPreview = Boolean(doc && canPreviewInline(doc.mime_type))
  const fileQuery = useQuery({
    queryKey: ['documents', 'file', id, doc?.file_hash],
    queryFn: ({ signal }) => fetchDocumentFile(id, signal),
    enabled: canPreview,
    gcTime: 0,
    staleTime: Infinity,
  })
  const file = fileQuery.data
  const [object, setObject] = useState<{ file: Blob; url: string } | null>(null)
  useEffect(() => {
    if (!file) return
    const url = URL.createObjectURL(file)
    const timer = setTimeout(() => setObject({ file, url }), 0)
    return () => {
      clearTimeout(timer)
      URL.revokeObjectURL(url)
    }
  }, [file])
  const previewUrl = object && object.file === file ? object.url : undefined

  if (docQuery.isLoading) return <Skeleton active />
  if (!doc) return null

  const canDelete = DELETABLE_STATUSES.has(doc.status)
  const canRetry = doc.status === 'failed'

  return (
    <div>
      <Link to="/documents" className="obs-back">
        返回文档
      </Link>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1 style={{ overflowWrap: 'anywhere' }}>{doc.name}</h1>
        </div>
        <Space wrap>
          <Button
            icon={<DownloadOutlined />}
            loading={downloadMutation.isPending}
            onClick={() => downloadMutation.mutate(doc.name)}
          >
            下载
          </Button>
          {canPreview && previewUrl && !isHtmlMime(doc.mime_type) ? (
            <Button icon={<EyeOutlined />} href={previewUrl} target="_blank" rel="noreferrer">
              新窗口打开
            </Button>
          ) : null}
          {isAdmin && canRetry ? (
            <Button
              icon={<RedoOutlined />}
              loading={retryMutation.isPending}
              onClick={() => retryMutation.mutate()}
            >
              重试解析
            </Button>
          ) : null}
          {isAdmin ? (
            <>
              <input
                ref={reindexInputRef}
                type="file"
                accept={ACCEPTED}
                style={{ display: 'none' }}
                onChange={onPickReindexFile}
              />
              <Button
                icon={<CloudUploadOutlined />}
                disabled={!isTerminalStatus(doc.status)}
                loading={reindexMutation.isPending}
                onClick={() => reindexInputRef.current?.click()}
              >
                上传新版本
              </Button>
            </>
          ) : null}
          <Versions id={id} version={doc.version ?? 1} />
          {manages ? (
            <Popconfirm
              title="确认删除该文档？"
              description="文档内容、所有片段和原文件会一并删除，无法恢复。"
              okText="删除"
              okButtonProps={{ danger: true }}
              cancelText="取消"
              disabled={!canDelete}
              onConfirm={() => deleteMutation.mutate()}
            >
              <Button
                danger
                icon={<DeleteOutlined />}
                disabled={!canDelete}
                loading={deleteMutation.isPending}
              >
                删除
              </Button>
            </Popconfirm>
          ) : null}
        </Space>
      </div>

      {doc.status === 'failed' && doc.error_message ? (
        <Alert
          type="error"
          title="处理失败"
          description={doc.error_message}
          showIcon
          style={{ marginBottom: 16 }}
        />
      ) : null}

      <div className="obs-card">
        <dl className="obs-facts">
          <dt>状态</dt>
          <dd>
            <DocStatus status={doc.status} />
          </dd>
          <dt>谁能看到</dt>
          <dd>
            {(doc.permission_tags ?? []).length === 0
              ? '全员'
              : `标签为 ${doc.permission_tags!.join('、')} 的角色`}
            {manages && (
              <Button
                size="small"
                type="link"
                style={{ padding: 0, marginLeft: 10 }}
                onClick={() => setTagsModalOpen(true)}
              >
                修改
              </Button>
            )}
          </dd>
          <dt>大小</dt>
          <dd>{formatSize(doc.size)}</dd>
          <dt>更新时间</dt>
          <dd>
            {new Date(doc.updated_at).toLocaleString('zh-CN', {
              dateStyle: 'long',
              timeStyle: 'short',
            })}
          </dd>
        </dl>
        <details className="obs-disclosure">
          <summary>技术信息</summary>
          <div className="obs-disclosure-body">
            <dl className="obs-facts" style={{ fontSize: 13 }}>
              <dt>文档 ID</dt>
              <dd>{doc.id}</dd>
              <dt>文件哈希</dt>
              <dd>{doc.file_hash}</dd>
              <dt>MIME 类型</dt>
              <dd>{doc.mime_type}</dd>
              <dt>上传时间</dt>
              <dd>{new Date(doc.created_at).toLocaleString('zh-CN')}</dd>
            </dl>
          </div>
        </details>
      </div>

      {doc.latest_task && doc.latest_task.status !== 'success' && (
        <section className="obs-section">
          <h2 className="obs-sec-title">处理进度</h2>
          <IngestionTaskProgress task={doc.latest_task} />
        </section>
      )}

      <section className="obs-section">
        <div className="obs-sec-head">
          <h2 className="obs-sec-title">检索片段</h2>
          <Input
            allowClear
            prefix={<SearchOutlined />}
            placeholder="在本页片段中查找"
            aria-label="在本页片段中查找"
            value={chunkSearch}
            onChange={(e) => setChunkSearch(e.target.value)}
            style={{ width: 230 }}
          />
        </div>
        <ChunksSection
          docStatus={doc.status}
          chunksQuery={chunksQuery}
          search={chunkSearch}
          canEdit={isAdmin}
          page={chunkPage}
          onPageChange={setChunkPage}
          onPickChunk={setActiveChunkId}
          onDeleteChunk={(cid) => deleteChunkMutation.mutate(cid)}
        />
      </section>

      <section className="obs-section">
        <h2 className="obs-sec-title" style={{ marginBottom: 12 }}>
          原文
        </h2>
        {!canPreview ? (
          <p className="obs-sec-note" style={{ margin: 0 }}>
            浏览器不能直接显示这种格式，请下载后查看。提取出的内容见上方的检索片段。
          </p>
        ) : fileQuery.error ? (
          <Alert type="error" title={fileQuery.error.message} />
        ) : !file || !previewUrl ? (
          <Skeleton active />
        ) : (
          <PreviewArea
            key={doc.file_hash}
            file={file}
            mimeType={doc.mime_type}
            previewUrl={previewUrl}
          />
        )}
      </section>

      <Modal
        title="检索片段"
        open={!!activeChunkId}
        onCancel={() => setActiveChunkId(null)}
        footer={null}
        width={760}
      >
        {chunkDetailQuery.isLoading ? (
          <Skeleton active />
        ) : chunkDetailQuery.data ? (
          <ChunkDetailBody
            key={`${chunkDetailQuery.data.id}-${chunkDetailQuery.data.chunk_hash}`}
            chunk={chunkDetailQuery.data}
            canEdit={isAdmin}
            saving={updateChunkMutation.isPending}
            onSave={(content, section_path) =>
              updateChunkMutation.mutate({
                chunkId: chunkDetailQuery.data!.id,
                content,
                section_path,
              })
            }
          />
        ) : null}
      </Modal>

      {isAdmin ? (
        <EditTagsModal
          open={tagsModalOpen}
          initial={doc.permission_tags ?? []}
          loading={tagsMutation.isPending}
          onCancel={() => setTagsModalOpen(false)}
          onSubmit={(tags) => tagsMutation.mutate(tags)}
        />
      ) : null}
    </div>
  )
}

function EditTagsModal({
  open,
  initial,
  loading,
  onCancel,
  onSubmit,
}: {
  open: boolean
  initial: string[]
  loading: boolean
  onCancel: () => void
  onSubmit: (tags: string[]) => void
}) {
  const [form] = Form.useForm<{ permission_tags: string[] }>()
  useEffect(() => {
    if (open) {
      form.setFieldsValue({ permission_tags: initial })
    }
  }, [open, initial, form])
  return (
    <Modal
      title="编辑权限标签"
      open={open}
      onCancel={onCancel}
      onOk={() => form.submit()}
      confirmLoading={loading}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={(values) => onSubmit(values.permission_tags ?? [])}
      >
        <Form.Item name="permission_tags" label="权限标签" extra="留空则全员可见">
          <PermissionTagsField />
        </Form.Item>
      </Form>
    </Modal>
  )
}

function PreviewArea({
  mimeType,
  previewUrl,
  file,
}: {
  mimeType: string
  previewUrl: string
  file: Blob
}) {
  if (isPdfMime(mimeType)) {
    return (
      <iframe
        title="document-preview"
        src={previewUrl}
        style={{ width: '100%', height: 720, border: 0, borderRadius: 12 }}
      />
    )
  }
  return <TextPreview file={file} html={isHtmlMime(mimeType)} />
}

interface ChunksQueryResult {
  isLoading: boolean
  data:
    | {
        items: DocumentChunkRead[]
        total: number
        stats?: {
          total: number
          avg_length: number
          min_length: number
          max_length: number
        } | null
      }
    | undefined
}

function ChunksSection({
  docStatus,
  chunksQuery,
  search,
  canEdit,
  page,
  onPageChange,
  onPickChunk,
  onDeleteChunk,
}: {
  docStatus: DocumentRead['status']
  chunksQuery: ChunksQueryResult
  search: string
  canEdit: boolean
  page: number
  onPageChange: (p: number) => void
  onPickChunk: (id: string) => void
  onDeleteChunk: (id: string) => void
}) {
  if (docStatus !== 'ready') {
    return <Empty description={`${getStatusLabel(docStatus)}，处理完成后会显示片段`} />
  }
  if (chunksQuery.isLoading) return <Skeleton active />
  const data = chunksQuery.data
  if (!data) return <Empty />

  const { items, total, stats } = data
  const kw = search.trim().toLowerCase()
  const shown = kw
    ? items.filter(
        (c) =>
          c.content_excerpt.toLowerCase().includes(kw) ||
          (c.section_path ?? '').toLowerCase().includes(kw),
      )
    : items

  return (
    <>
      {stats && (
        <p className="obs-sec-note" style={{ margin: '0 0 12px' }}>
          共 {stats.total} 段，平均 {Math.round(stats.avg_length)} 字，最短 {stats.min_length}{' '}
          字，最长 {stats.max_length} 字
        </p>
      )}
      {shown.length === 0 && <div className="obs-empty">本页没有匹配的片段。</div>}
      {shown.map((chunk) => (
        <div key={chunk.id} className="obs-chunk">
          <span className="obs-chunk-index">{chunk.chunk_index + 1}</span>
          <div style={{ minWidth: 0 }}>
            <div className="obs-chunk-text">{chunk.content_excerpt}</div>
            {(chunk.page_no || chunk.section_path) && (
              <div className="obs-source-meta">
                {[chunk.page_no && `第 ${chunk.page_no} 页`, chunk.section_path]
                  .filter(Boolean)
                  .join('，')}
              </div>
            )}
          </div>
          <Space size={4}>
            <Button type="link" size="small" onClick={() => onPickChunk(chunk.id)}>
              {canEdit ? '查看和编辑' : '查看全文'}
            </Button>
            {canEdit && (
              <Popconfirm
                title="删除这个片段？"
                description="删除后检索不到这段内容。"
                okText="删除"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                onConfirm={() => onDeleteChunk(chunk.id)}
              >
                <Button type="link" size="small" danger>
                  删除
                </Button>
              </Popconfirm>
            )}
          </Space>
        </div>
      ))}
      <div style={{ marginTop: 12, textAlign: 'right' }}>
        <Pagination
          current={page}
          pageSize={CHUNK_PAGE_SIZE}
          total={total}
          showSizeChanger={false}
          hideOnSinglePage
          onChange={onPageChange}
        />
      </div>
    </>
  )
}

const TASK_TYPE_LABEL: Record<IngestionTaskRead['task_type'], string> = {
  ingest: '首次处理',
  reindex: '更新版本',
}

const TASK_STATUS_LABEL: Record<IngestionTaskRead['status'], string> = {
  pending: '排队中',
  running: '执行中',
  success: '已完成',
  failed: '失败',
}

function IngestionTaskProgress({ task }: { task: IngestionTaskRead }) {
  // pending 阶段还没确定 progress_total，按 0% 展示
  const percent =
    task.progress_total > 0
      ? Math.min(100, Math.round((task.progress_done / task.progress_total) * 100))
      : 0
  return (
    <>
      <p className="obs-sec-note">
        {TASK_TYPE_LABEL[task.task_type]}，{TASK_STATUS_LABEL[task.status]}，开始于{' '}
        {new Date(task.created_at).toLocaleString('zh-CN')}
      </p>
      <Progress
        percent={percent}
        status={
          task.status === 'failed' ? 'exception' : task.status === 'success' ? 'success' : 'active'
        }
        format={() =>
          task.progress_total > 0
            ? `${task.progress_done} / ${task.progress_total}`
            : task.status === 'success'
              ? '完成'
              : '等待中'
        }
      />
      {task.error_message ? (
        <Alert type="error" title="处理失败" description={task.error_message} />
      ) : null}
    </>
  )
}

function ChunkDetailBody({
  chunk,
  canEdit,
  saving,
  onSave,
}: {
  chunk: DocumentChunkDetail
  canEdit: boolean
  saving: boolean
  onSave: (content: string, sectionPath: string | null) => void
}) {
  const [editing, setEditing] = useState(false)
  const [draftContent, setDraftContent] = useState(chunk.content)
  const [draftSection, setDraftSection] = useState(chunk.section_path ?? '')

  return (
    <div>
      <Space style={{ marginBottom: 12, width: '100%', justifyContent: 'space-between' }} wrap>
        <Space wrap>
          <span className="obs-sec-note">
            {[
              `第 ${chunk.chunk_index + 1} 段`,
              chunk.page_no && `第 ${chunk.page_no} 页`,
              chunk.section_path,
              `${draftContent.length} 字`,
            ]
              .filter(Boolean)
              .join('，')}
          </span>
          <EvidenceButton documentId={chunk.document_id} chunkId={chunk.id} />
        </Space>
        {canEdit && !editing ? (
          <Button icon={<EditOutlined />} onClick={() => setEditing(true)}>
            编辑
          </Button>
        ) : null}
      </Space>

      {editing ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Input
            value={draftSection}
            onChange={(e) => setDraftSection(e.target.value)}
            placeholder="所属章节（可选）"
          />
          <Input.TextArea
            value={draftContent}
            onChange={(e) => setDraftContent(e.target.value)}
            rows={12}
          />
          <Space style={{ justifyContent: 'flex-end' }}>
            <Button onClick={() => setEditing(false)}>取消</Button>
            <Button
              type="primary"
              loading={saving}
              disabled={!draftContent.trim()}
              onClick={() => onSave(draftContent, draftSection.trim() || null)}
            >
              保存并更新索引
            </Button>
          </Space>
        </div>
      ) : (
        <div className="obs-longtext">{chunk.content}</div>
      )}
    </div>
  )
}
