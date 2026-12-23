import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Skeleton } from 'antd'
import { ArrowLeftOutlined, CloseOutlined, ExpandOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { plainText } from '@/chat/plainText'
import { getEvidence } from '@/client/sdk.gen'
import type { CitationRead } from '@/client/types.gen'
import { EvidenceModal } from '@/components/Evidence'
import { PdfPage } from '@/components/PdfPage'
import { SourceList } from '@/components/SourceList'

interface Props {
  citations: CitationRead[]
  selected: CitationRead | null
  onSelect: (c: CitationRead | null) => void
  /** 仅窄屏显示：来源栏全屏打开时用它返回对话 */
  onClose: () => void
}

export function EvidenceWorkspacePane({ citations, selected, onSelect, onClose }: Props) {
  return (
    <>
      <div className="obs-source-head">
        {selected ? (
          <Button type="text" icon={<ArrowLeftOutlined />} onClick={() => onSelect(null)}>
            全部来源
          </Button>
        ) : (
          <span>来源</span>
        )}
        <Button
          type="text"
          className="obs-only-narrow"
          icon={<CloseOutlined />}
          aria-label="返回对话"
          onClick={onClose}
        />
      </div>
      <div className="obs-source-body">
        {selected ? (
          <SourceDetail key={selected.chunk_id} citation={selected} />
        ) : (
          <SourceList citations={citations} onSelect={onSelect} />
        )}
      </div>
    </>
  )
}

function SourceDetail({ citation }: { citation: CitationRead }) {
  const [fullscreen, setFullscreen] = useState(false)
  const documentId = citation.document_id ?? ''
  const chunkId = citation.chunk_id ?? ''
  const query = useQuery({
    queryKey: ['evidence', documentId, chunkId],
    enabled: Boolean(documentId && chunkId),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: documentId, chunk_id: chunkId }, signal })).data!,
  })
  const ev = query.data

  return (
    <>
      <div style={{ display: 'flex', gap: 9, alignItems: 'baseline' }}>
        <span className="obs-cite-pill">{citation.ordinal}</span>
        <Link to={`/documents/${documentId}`} style={{ overflowWrap: 'anywhere', fontWeight: 500 }}>
          {citation.document_name}
        </Link>
      </div>
      <div className="obs-source-meta" style={{ marginBottom: 12 }}>
        {[ev?.page && `第 ${ev.page} 页`, ev?.version && `版本 ${ev.version}`, ev?.ocr && '扫描识别']
          .filter(Boolean)
          .join('，')}
      </div>
      {query.isError ? (
        <Alert type="warning" title="原文已变更、被删除，或你当前无权访问。" />
      ) : !ev ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : (
        <>
          <div className="obs-quote">{plainText(ev.quote)}</div>
          {ev.image && (
            <>
              <PdfPage image={ev.image} boxes={ev.boxes} maxHeight="52vh" />
              <Button
                type="link"
                icon={<ExpandOutlined />}
                style={{ padding: 0, marginTop: 8 }}
                onClick={() => setFullscreen(true)}
              >
                放大查看原页
              </Button>
            </>
          )}
        </>
      )}
      {fullscreen && (
        <EvidenceModal
          documentId={documentId}
          chunkId={chunkId}
          close={() => setFullscreen(false)}
        />
      )}
    </>
  )
}
