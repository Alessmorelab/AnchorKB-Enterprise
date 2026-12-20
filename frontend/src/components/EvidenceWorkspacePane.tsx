import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Empty, Skeleton, Space, Tag } from 'antd'
import {
  AimOutlined,
  ArrowLeftOutlined,
  ExpandOutlined,
  FileTextOutlined,
} from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { getEvidence } from '@/client/sdk.gen'
import type { CitationRead } from '@/client/types.gen'
import { EvidenceModal } from '@/components/Evidence'

interface Props {
  citations: CitationRead[]
  selected: CitationRead | null
  onSelect: (c: CitationRead | null) => void
  refused?: boolean
}

export function EvidenceWorkspacePane({ citations, selected, onSelect, refused }: Props) {
  const [zoom, setZoom] = useState(100)
  const [highlight, setHighlight] = useState(true)
  const [fullscreen, setFullscreen] = useState(false)
  const frameRef = useRef<HTMLDivElement>(null)

  const docId = selected?.document_id ?? ''
  const chunkId = selected?.chunk_id ?? ''

  const evidenceQuery = useQuery({
    queryKey: ['evidence', docId, chunkId],
    enabled: Boolean(docId && chunkId),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: docId, chunk_id: chunkId }, signal })).data!,
  })

  const scrollToBox = () => {
    const el = frameRef.current
    const box = evidenceQuery.data?.boxes?.[0]
    if (!el || !box) return
    el.scrollTo({
      top: box[1] * el.scrollHeight - el.clientHeight * 0.3,
      left: box[0] * el.scrollWidth - 24,
    })
  }

  if (selected) {
    const ev = evidenceQuery.data
    return (
      <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
        <div
          style={{
            padding: '10px 14px',
            borderBottom: '1px solid var(--obs-border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 8,
          }}
        >
          <Space size={6}>
            <Button
              size="small"
              icon={<ArrowLeftOutlined />}
              onClick={() => onSelect(null)}
            >
              返回切片
            </Button>
            <span className="obs-pill obs-pill-emerald">原文档定位</span>
          </Space>
          <Button
            size="small"
            icon={<ExpandOutlined />}
            onClick={() => setFullscreen(true)}
          >
            大屏
          </Button>
        </div>

        <div style={{ padding: 14, overflowY: 'auto', flex: 1 }}>
          <div
            style={{
              padding: '8px 10px',
              borderRadius: 8,
              background: 'var(--obs-surface)',
              border: '1px solid var(--obs-border)',
              marginBottom: 10,
              fontSize: 12.5,
            }}
          >
            <Space wrap size={6}>
              <span className="obs-cite-pill">[{selected.ordinal}]</span>
              <Link to={`/documents/${docId}`} style={{ fontWeight: 600 }}>
                {selected.document_name}
              </Link>
              {ev?.page && <Tag color="blue">PDF 第 {ev.page} 页</Tag>}
              {ev?.version && <Tag>v{ev.version}</Tag>}
            </Space>
          </div>

          {evidenceQuery.isError ? (
            <Alert
              type="warning"
              title="原文已变更、被删除或当前无权访问。"
              style={{ marginBottom: 10 }}
            />
          ) : !ev ? (
            <Skeleton active paragraph={{ rows: 4 }} />
          ) : (
            <>
              <div
                style={{
                  background: 'rgba(245, 158, 11, 0.1)',
                  borderLeft: '3px solid var(--obs-amber)',
                  borderRadius: 6,
                  padding: '8px 10px',
                  fontSize: 12,
                  lineHeight: 1.6,
                  maxHeight: 128,
                  overflowY: 'auto',
                  whiteSpace: 'pre-wrap',
                  marginBottom: 10,
                }}
              >
                {ev.quote}
              </div>

              {ev.image ? (
                <>
                  <Space wrap style={{ marginBottom: 8 }}>
                    <Button
                      size="small"
                      onClick={() => {
                        setZoom((z) => (z === 100 ? 160 : 100))
                        requestAnimationFrame(scrollToBox)
                      }}
                    >
                      {zoom === 100 ? '放大 1.6×' : '适应宽度 1×'}
                    </Button>
                    <Button
                      size="small"
                      disabled={!ev.boxes.length}
                      onClick={() => {
                        setHighlight((h) => !h)
                        scrollToBox()
                      }}
                    >
                      {highlight ? '隐藏金框' : '显示金框'}
                    </Button>
                    {!ev.boxes.length && (
                      <span style={{ fontSize: 11.5, color: 'var(--obs-muted)' }}>
                        无坐标框，展示整页
                      </span>
                    )}
                  </Space>
                  <div
                    ref={frameRef}
                    style={{
                      maxHeight: '52vh',
                      overflow: 'auto',
                      border: '1px solid var(--obs-border-strong)',
                      borderRadius: 8,
                      background: '#fff',
                    }}
                  >
                    <div style={{ position: 'relative', width: `${zoom}%` }}>
                      <img
                        alt="PDF 原页"
                        src={`data:image/png;base64,${ev.image}`}
                        style={{ display: 'block', width: '100%' }}
                        onLoad={scrollToBox}
                      />
                      {highlight &&
                        ev.boxes.map(([l, t, r, b], i) => (
                          <div
                            key={i}
                            style={{
                              position: 'absolute',
                              left: `${l * 100}%`,
                              top: `${t * 100}%`,
                              width: `${(r - l) * 100}%`,
                              height: `${(b - t) * 100}%`,
                              background: 'rgba(245, 158, 11, 0.28)',
                              outline: '2px solid #f59e0b',
                              outlineOffset: 2,
                              borderRadius: 2,
                              pointerEvents: 'none',
                            }}
                          />
                        ))}
                    </div>
                  </div>
                </>
              ) : (
                <Alert
                  type="info"
                  title="非 PDF 文档已定位至原文切片，可点击上方文件名查看完整文档。"
                />
              )}
            </>
          )}
        </div>

        {fullscreen && docId && chunkId && (
          <EvidenceModal
            documentId={docId}
            chunkId={chunkId}
            close={() => setFullscreen(false)}
          />
        )}
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <div
        style={{
          padding: '10px 14px',
          borderBottom: '1px solid var(--obs-border)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <strong style={{ fontSize: 13.5 }}>
          <FileTextOutlined style={{ marginRight: 6, color: '#60a5fa' }} />
          证据工作区
        </strong>
        {refused ? (
          <span className="obs-pill obs-pill-amber">已拒答</span>
        ) : (
          <span className="obs-pill obs-pill-emerald">水合切片 {citations.length} 条</span>
        )}
      </div>

      <div style={{ padding: 12, overflowY: 'auto', flex: 1 }}>
        {citations.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="提问后在此展示召回证据，点击回答中的 [1] 编号可直接分屏定位 PDF 原页金框"
          />
        ) : (
          citations.map((c) => {
            const ext = c.document_name.split('.').pop()?.toUpperCase() || 'DOC'
            const scorePct =
              c.retrieval_meta?.rerank_score != null
                ? `${Math.round(c.retrieval_meta.rerank_score * 100)}%`
                : c.retrieval_meta?.vector_score != null
                  ? `${Math.min(100, Math.round(c.retrieval_meta.vector_score * 100))}%`
                  : null
            return (
              <div
                key={`${c.ordinal}-${c.chunk_id}`}
                style={{
                  background: 'var(--obs-surface)',
                  border: '1px solid var(--obs-border)',
                  borderRadius: 10,
                  padding: '10px 12px',
                  marginBottom: 10,
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 6,
                    marginBottom: 6,
                  }}
                >
                  <Space size={6}>
                    <span className="obs-cite-pill">[{c.ordinal}]</span>
                    <Tag
                      color={ext === 'PDF' ? 'volcano' : ext === 'DOCX' ? 'blue' : 'cyan'}
                      style={{ margin: 0 }}
                    >
                      {ext}
                    </Tag>
                    {c.page_no && <Tag style={{ margin: 0 }}>P{c.page_no}</Tag>}
                  </Space>
                  {scorePct && (
                    <span style={{ fontSize: 11.5, color: 'var(--obs-emerald)', fontWeight: 600 }}>
                      相关度 {scorePct}
                    </span>
                  )}
                </div>
                <div
                  style={{
                    fontSize: 12.5,
                    fontWeight: 600,
                    color: 'var(--obs-text-strong)',
                    marginBottom: 4,
                    wordBreak: 'break-all',
                  }}
                >
                  {c.document_name}
                </div>
                {c.retrieval_meta?.graph_path && (
                  <div style={{ fontSize: 11.5, color: '#34d399', marginBottom: 4 }}>
                    图谱路径：{c.retrieval_meta.graph_path}
                  </div>
                )}
                <div
                  style={{
                    fontSize: 12,
                    color: 'var(--obs-muted)',
                    lineHeight: 1.55,
                    display: '-webkit-box',
                    WebkitLineClamp: 4,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden',
                    marginBottom: 8,
                  }}
                >
                  {c.quote}
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <Space size={4} wrap>
                    {(c.retrieval_meta?.sources ?? []).map((s) => (
                      <Tag key={s} style={{ margin: 0, fontSize: 11 }}>
                        {s}
                      </Tag>
                    ))}
                  </Space>
                  {c.document_id && c.chunk_id && (
                    <Button
                      size="small"
                      type="link"
                      icon={<AimOutlined />}
                      onClick={() => onSelect(c)}
                      style={{ padding: 0 }}
                    >
                      原页定位
                    </Button>
                  )}
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
