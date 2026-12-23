import { useQuery } from '@tanstack/react-query'
import { authHeaders, checkSession } from '@/api/session'
import { formatApiError } from '@/utils/errors'

export type Library = { id: number; name: string; role: string; archived: boolean }

export const currentId = Number(sessionStorage.getItem('kb')) || 1

export const roles: Record<string, string> = {
  owner: '所有者',
  manager: '管理员',
  editor: '编辑者',
  reader: '只读',
}

export const modes: Record<string, string> = {
  auto: '自动选择',
  vector: '语义检索',
  hybrid: '混合检索',
  graph: '图谱增强',
  agent: '智能体',
  mcp: '外部工具',
}

export function switchLibrary(id: number) {
  sessionStorage.setItem('kb', String(id))
  window.location.assign('/')
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch('/api/' + path, init)
  if (!res.ok) {
    await checkSession(res)
    throw new Error(await formatApiError(res))
  }
  return res
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await request(path, {
    method,
    headers: {
      ...authHeaders(),
      'Content-Type': 'application/json',
      // 知识库本身的管理接口不属于任何一个库
      ...(path.startsWith('libraries') && { 'X-KB-ID': '1' }),
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  return res.status === 204 ? (undefined as T) : res.json()
}

/** 需要登录凭证的下载不能直接用链接，取回后再交给浏览器保存。 */
export async function download(path: string, filename: string): Promise<void> {
  const blob = await (await request(path, { headers: authHeaders() })).blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export function useLibraries() {
  const query = useQuery({
    queryKey: ['libraries'],
    queryFn: () => api<Library[]>('libraries'),
    refetchInterval: 15000,
  })
  const current = query.data?.find((k) => k.id === currentId && !k.archived)
  const manages = ['owner', 'manager'].includes(current?.role ?? '')
  return { query, current, manages, edits: manages || current?.role === 'editor' }
}
