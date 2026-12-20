/** 文档原文件 URL 工具：与后端 GET /documents/{id}/file 对齐。 */

import { getAuthToken } from '@/stores/authStore'

const MARKDOWN_MIMES = new Set([
  'text/markdown',
  'text/x-markdown',
  'text/plain',
])

const PREVIEWABLE_MIMES = new Set([
  'application/pdf',
  'text/html',
  'application/xhtml+xml',
  ...MARKDOWN_MIMES,
])

export async function fetchDocumentFile(documentId: string, signal?: AbortSignal) {
  const res = await fetch(`/api/documents/${documentId}/file`, {
    headers: { 'X-KB-ID':sessionStorage.getItem('kb')||'1',Authorization: `Bearer ${getAuthToken()}` },
    signal,
  })
  if (!res.ok) throw new Error(`读取原文件失败（${res.status}）`)
  const blob = await res.blob()
  // HTML 仅在无脚本的沙箱中展示，下载链接使用二进制类型。
  return isHtmlMime(blob.type.split(';')[0] ?? '') ? blob.slice(0, blob.size, 'application/octet-stream') : blob
}

/** 浏览器是否能内联预览该 mime 类型。DOCX 不行。 */
export function canPreviewInline(mimeType: string): boolean {
  return PREVIEWABLE_MIMES.has(mimeType)
}

export function isMarkdownMime(mimeType: string): boolean {
  return MARKDOWN_MIMES.has(mimeType)
}

export function isPdfMime(mimeType: string): boolean {
  return mimeType === 'application/pdf'
}

export function isHtmlMime(mimeType: string): boolean {
  return mimeType === 'text/html' || mimeType === 'application/xhtml+xml'
}
