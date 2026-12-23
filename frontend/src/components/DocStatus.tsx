import type { DocumentRead } from '@/client/types.gen'
import { getStatusLabel } from '@/utils/documentStatus'

export function DocStatus({ status }: { status: DocumentRead['status'] }) {
  const tone = status === 'ready' ? 'ok' : status === 'failed' ? 'bad' : 'warn'
  return <span className={`obs-status ${tone}`}>{getStatusLabel(status)}</span>
}
