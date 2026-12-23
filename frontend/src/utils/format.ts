export function formatSize(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

export function formatSeconds(ms: number | null | undefined): string {
  return ms == null ? '—' : `${(ms / 1000).toFixed(1)} 秒`
}

export function formatCount(n: number): string {
  if (n >= 10_000) return `${(n / 10_000).toFixed(1)} 万`
  return n.toLocaleString()
}

export function formatCost(cost: number | null | undefined): string {
  return cost == null ? '—' : `¥${cost.toFixed(cost < 1 ? 4 : 2)}`
}

export function formatTime(iso: string | null | undefined, empty = '—'): string {
  if (!iso) return empty
  return new Date(iso).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
}
