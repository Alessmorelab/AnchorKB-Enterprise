import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Drawer, Skeleton } from 'antd'
import { Link } from 'react-router-dom'
import { bestSentence, sentences } from '@/chat/excerpt'
import { plainText } from '@/chat/plainText'
import { shortTitle } from '@/chart/soundings'
import { getEvidence } from '@/client/sdk.gen'
import { PdfPage } from '@/components/PdfPage'

interface Props {
  documentId: string
  chunkId: string
  /** 这段原文支持的说法，用来划出对应的那一句 */
  claim?: string
}

export function EvidenceButton({
  label = '查看原文',
  className = 'obs-link',
  ...props
}: Props & { label?: string; className?: string }) {
  const [open, setOpen] = useState(false)
  // 关闭动画结束后才卸载
  const [alive, setAlive] = useState(false)
  return (
    <>
      <button
        type="button"
        className={className}
        onClick={() => {
          setAlive(true)
          setOpen(true)
        }}
      >
        {label}
      </button>
      {alive && (
        <EvidenceDrawer
          {...props}
          open={open}
          close={() => setOpen(false)}
          onClosed={() => setAlive(false)}
        />
      )}
    </>
  )
}

/** 从右侧滑出的原文，与问答页的出处同侧。 */
export function EvidenceDrawer({
  documentId,
  chunkId,
  claim = '',
  open = true,
  close,
  onClosed,
}: Props & { open?: boolean; close: () => void; onClosed?: () => void }) {
  const { data, isError } = useQuery({
    queryKey: ['evidence', documentId, chunkId],
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: documentId, chunk_id: chunkId }, signal })).data!,
  })
  const parts = sentences(plainText(data?.quote ?? ''))
  const at = claim ? bestSentence(parts, claim) : -1

  return (
    <Drawer
      size={640}
      open={open}
      onClose={close}
      afterOpenChange={(visible) => !visible && onClosed?.()}
      title="原文"
    >
      {isError ? (
        <Alert type="warning" title="原文已变更、被删除，或你无权访问，请重新检索。" />
      ) : !data ? (
        <Skeleton active />
      ) : (
        <>
          <Link
            to={`/documents/${documentId}`}
            onClick={close}
            viewTransition
            className="obs-evidence-name"
          >
            {shortTitle(data.name, 80)}
          </Link>
          <p className="obs-source-meta">
            {[
              data.page && `第 ${data.page} 页`,
              `版本 ${data.version}`,
              data.ocr && '扫描识别',
            ]
              .filter(Boolean)
              .join('，')}
          </p>
          <blockquote className="obs-quote">
            {parts.map((part, i) => (i === at ? <mark key={i}>{part}</mark> : part))}
          </blockquote>
          {data.image && <PdfPage image={data.image} boxes={data.boxes} maxHeight="70vh" />}
        </>
      )}
    </Drawer>
  )
}
