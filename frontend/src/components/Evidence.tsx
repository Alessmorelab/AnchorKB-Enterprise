import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Modal, Skeleton, Space, Tag } from 'antd'
import { AimOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { getEvidence } from '@/client/sdk.gen'

interface Props {
  documentId: string
  chunkId: string
  label?: string
}

export function EvidenceButton({ label = '定位原文', ...props }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button size="small" type="link" icon={<AimOutlined />} onClick={() => setOpen(true)}>
        {label}
      </Button>
      {open && <EvidenceModal {...props} close={() => setOpen(false)} />}
    </>
  )
}

export function EvidenceModal({ documentId, chunkId, close }: Props & { close: () => void }) {
  const [zoom, setZoom] = useState(100)
  const [highlight, setHighlight] = useState(true)
  const frame = useRef<HTMLDivElement>(null)
  const { data, isError } = useQuery({
    queryKey: ['evidence', documentId, chunkId],
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: documentId, chunk_id: chunkId }, signal })).data!,
  })
  function locate() {
    const el = frame.current
    const box = data?.boxes[0]
    if (!el || !box) return
    el.scrollTo({
      top: box[1] * el.scrollHeight - el.clientHeight * 0.35,
      left: box[0] * el.scrollWidth - 36,
    })
  }
  return (
    <Modal open onCancel={close} footer={null} width={920} style={{ top: 24 }} title="原文溯源">
      {isError ? (
        <Alert type="warning" message="原文已变更、被删除或无权访问，请重新检索。" />
      ) : !data ? (
        <Skeleton active />
      ) : (
        <>
          <Space wrap style={{ marginBottom: 12 }}>
            <Link to={`/documents/${documentId}`} onClick={close}>
              {data.name}
            </Link>
            <Tag>v{data.version}</Tag>
            {data.page && <Tag color="blue">第 {data.page} 页</Tag>}
            {data.ocr && <Tag>OCR</Tag>}
            {data.image && (
              <>
                <Button size="small" onClick={() => { setZoom(zoom === 100 ? 160 : 100); requestAnimationFrame(locate) }}>
                  {zoom === 100 ? '放大' : '适应宽度'}
                </Button>
                <Button
                  size="small"
                  disabled={!data.boxes.length}
                  onClick={() => {
                    setHighlight(!highlight)
                    locate()
                  }}
                >
                  {highlight ? '隐藏高亮' : '显示高亮'}
                </Button>
              </>
            )}
          </Space>
          <div
            style={{
              background: '#fff9e9',
              borderLeft: '3px solid #e4a11b',
              padding: 12,
              marginBottom: 12,
              maxHeight: 155,
              overflow: 'auto',
              whiteSpace: 'pre-wrap',
              overflowWrap: 'anywhere',
            }}
          >
            {data.quote}
          </div>
          {data.image && !data.boxes.length && (
            <Alert type="info" message="该切片没有可用坐标，仅展示原页。" />
          )}
          {data.image && (
            <div ref={frame} style={{ maxHeight: '57vh', overflow: 'auto', border: '1px solid #dce3ea' }}>
              <div style={{ position: 'relative', width: zoom + '%' }}>
                <img
                  alt="PDF 原页"
                  src={'data:image/png;base64,' + data.image}
                  style={{ display: 'block', width: '100%' }}
                  onLoad={locate}
                />
                {highlight &&
                  data.boxes.map(([l, t, r, b], i) => (
                    <div
                      key={i}
                      aria-label="证据高亮"
                      style={{
                        position: 'absolute',
                        left: l * 100 + '%',
                        top: t * 100 + '%',
                        width: (r - l) * 100 + '%',
                        height: (b - t) * 100 + '%',
                        background: '#ffcb0038',
                        outline: '2px solid #e49c09',
                        outlineOffset: 2,
                        borderRadius: 2,
                        pointerEvents: 'none',
                      }}
                    />
                  ))}
              </div>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}
