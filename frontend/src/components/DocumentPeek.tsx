import { useEffect } from 'react'
import { Alert, Button, Drawer } from 'antd'
import { CloseOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { shortTitle } from '@/chart/soundings'
import type { DocumentRead } from '@/client/types.gen'
import { AskDocument } from '@/components/AskDocument'
import { DocumentText } from '@/components/DocumentText'
import { formatSize, formatTime } from '@/utils/format'

/**
 * 不离开列表就能读到文档内容，确认是不是要找的那份。
 * 不遮挡列表：开着它可以继续点别的行，也可以用上下方向键切换。
 */
export function DocumentPeek({
  docs,
  id,
  onChange,
}: {
  docs: DocumentRead[]
  id: string | null
  onChange: (id: string | null) => void
}) {
  const navigate = useNavigate()
  const at = docs.findIndex((d) => d.id === id)
  const doc = docs[at]
  const tags = doc?.permission_tags ?? []

  useEffect(() => {
    if (!doc) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input, textarea, select, [role="dialog"] iframe')) return
      if (e.key === 'Escape') onChange(null)
      const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0
      const next = docs[at + step]
      if (!step || !next) return
      e.preventDefault()
      onChange(next.id)
      document.querySelector(`[data-row-key="${next.id}"]`)?.scrollIntoView({ block: 'nearest' })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [doc, docs, at, onChange])

  return (
    <Drawer
      size={600}
      mask={false}
      open={Boolean(doc)}
      onClose={() => onChange(null)}
      closable={false}
      title={null}
      className="obs-peek-drawer"
    >
      {doc && (
        <div className="obs-peek" key={doc.id}>
          <header>
            <div>
              <h2>{shortTitle(doc.name, 80)}</h2>
              <p>
                <span>{tags.length ? `仅 ${tags.join('、')} 可见` : '全员可见'}</span>
                <span>{formatSize(doc.size)}</span>
                <span>{formatTime(doc.updated_at)}更新</span>
              </p>
            </div>
            <Button onClick={() => navigate(`/documents/${doc.id}`, { viewTransition: true })}>
              打开
            </Button>
            <Button
              type="text"
              aria-label="关闭"
              icon={<CloseOutlined />}
              onClick={() => onChange(null)}
            />
          </header>
          {doc.status === 'ready' ? (
            <>
              <AskDocument title={shortTitle(doc.name, 120)} />
              <DocumentText doc={doc} pageSize={12} />
            </>
          ) : (
            <Alert
              type={doc.status === 'failed' ? 'error' : 'info'}
              title={doc.error_message ?? '还在处理，完成后可以在这里阅读。'}
            />
          )}
        </div>
      )}
    </Drawer>
  )
}
