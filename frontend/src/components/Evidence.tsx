import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Modal, Skeleton } from 'antd'
import { Link } from 'react-router-dom'
import { getEvidence } from '@/client/sdk.gen'
import { PdfPage } from '@/components/PdfPage'

interface Props {
  documentId: string
  chunkId: string
}

export function EvidenceButton({
  label = '查看原文',
  className = 'obs-link',
  ...props
}: Props & { label?: string; className?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={className} onClick={() => setOpen(true)}>
        {label}
      </button>
      {open && <EvidenceModal {...props} close={() => setOpen(false)} />}
    </>
  )
}

export function EvidenceModal({ documentId, chunkId, close }: Props & { close: () => void }) {
  const { data, isError } = useQuery({
    queryKey: ['evidence', documentId, chunkId],
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: documentId, chunk_id: chunkId }, signal })).data!,
  })
  return (
    <Modal open onCancel={close} footer={null} width={920} style={{ top: 24 }} title="原文">
      {isError ? (
        <Alert type="warning" title="原文已变更、被删除，或你无权访问，请重新检索。" />
      ) : !data ? (
        <Skeleton active />
      ) : (
        <>
          <Link to={`/documents/${documentId}`} onClick={close} style={{ fontWeight: 500 }}>
            {data.name}
          </Link>
          <div className="obs-source-meta" style={{ marginBottom: 12 }}>
            {[
              data.page && `第 ${data.page} 页`,
              `版本 ${data.version}`,
              data.ocr && '扫描识别',
            ]
              .filter(Boolean)
              .join('，')}
          </div>
          <div className="obs-quote" style={{ maxHeight: 160, overflow: 'auto' }}>
            {data.quote}
          </div>
          {data.image && <PdfPage image={data.image} boxes={data.boxes} maxHeight="57vh" />}
        </>
      )}
    </Modal>
  )
}
