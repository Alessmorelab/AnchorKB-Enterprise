import type { DocumentRead } from '@/client/types.gen'

type DocumentStatus = DocumentRead['status']

const TERMINAL_STATUSES: ReadonlySet<DocumentStatus> = new Set(['ready', 'failed'])

const STATUS_LABELS: Record<DocumentStatus, string> = {
  uploading: '上传中',
  parsing: '解析中',
  indexing: '索引中',
  ready: '可检索',
  failed: '处理失败',
}

export function isTerminalStatus(status: DocumentStatus): boolean {
  return TERMINAL_STATUSES.has(status)
}

export function getStatusLabel(status: DocumentStatus): string {
  return STATUS_LABELS[status]
}
