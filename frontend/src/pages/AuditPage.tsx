import { useEffect, useState } from 'react'
import { Alert, App, Button, Input, Pagination, Select, Skeleton } from 'antd'
import { DownloadOutlined, SearchOutlined } from '@ant-design/icons'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { download, roles } from '@/api/workspace'
import { listAuditActions, listAuditLogs } from '@/client/sdk.gen'
import type { AuditRead } from '@/client/types.gen'

const CATEGORIES: Record<string, string> = {
  auth: '登录与密码',
  chat: '问答',
  api_key: 'API 密钥',
  user: '用户',
  role: '角色',
  library: '知识库',
  document: '文档',
  chunk: '片段',
  fact: '词条',
  alias: '实体名称',
  feedback: '回答反馈',
  audit: '日志',
}

const RANGES = [
  { label: '全部时间', value: 0 },
  { label: '最近 24 小时', value: 1 },
  { label: '最近 7 天', value: 7 },
  { label: '最近 30 天', value: 30 },
]

/** 按日期归拢，同一天的排在一起。 */
function byDay(items: AuditRead[]): [string, AuditRead[]][] {
  const days = new Map<string, AuditRead[]>()
  for (const item of items) {
    const day = new Date(item.created_at).toLocaleDateString('zh-CN', {
      year: 'numeric',
      month: 'long',
      day: 'numeric',
      weekday: 'long',
    })
    days.set(day, [...(days.get(day) ?? []), item])
  }
  return [...days]
}

const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })

function describe({ detail, target_name }: AuditRead): string {
  const d = detail as Record<string, string | undefined>
  const show = (v?: string) => (v ? (roles[v] ?? v) : '无')
  return [
    'after' in d && ('before' in d ? `${show(d.before)} → ${show(d.after)}` : show(d.after)),
    'before' in d && !('after' in d) && `原为 ${show(d.before)}`,
    d.roles != null && `角色：${d.roles || '无'}`,
    d.canonical && target_name && `统一为“${d.canonical}”`,
    d.reason,
    d.result,
    d.via === 'api_key' && '通过 API 密钥',
  ]
    .filter(Boolean)
    .join('，')
}

export function AuditPage() {
  const { message } = App.useApp()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [action, setAction] = useState<string>()
  const [since, setSince] = useState<string>()
  const [range, setRange] = useState(0)
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [exporting, setExporting] = useState(false)

  useEffect(() => {
    const timer = setTimeout(() => {
      setQ(search.trim())
      setPage(1)
    }, 300)
    return () => clearTimeout(timer)
  }, [search])

  const filters = { action, since, q: q || undefined }
  const query = useQuery({
    queryKey: ['audit', page, pageSize, filters],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      (await listAuditLogs({ query: { ...filters, page, page_size: pageSize } })).data!,
  })
  const actions = useQuery({
    queryKey: ['audit', 'actions'],
    staleTime: Infinity,
    queryFn: async () => (await listAuditActions()).data!,
  })

  // 选分类查看该类全部操作，也可以只看其中一种
  const options = Object.entries(CATEGORIES).map(([category, label]) => ({
    label,
    options: [
      { value: category, label: `${label}（全部）` },
      ...(actions.data ?? [])
        .filter((a) => a.action.startsWith(`${category}.`))
        .map((a) => ({ value: a.action, label: a.label })),
    ],
  }))

  async function exportCsv() {
    setExporting(true)
    try {
      const params = new URLSearchParams(
        Object.entries(filters).filter((e): e is [string, string] => Boolean(e[1])),
      )
      await download(`admin/audit/export?${params}`, '操作日志.csv')
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setExporting(false)
    }
  }

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>操作日志</h1>
          <span>谁在什么时候改了什么。日志只能查看，不能修改。</span>
        </div>
        <Button icon={<DownloadOutlined />} loading={exporting} onClick={exportCsv}>
          导出 CSV
        </Button>
      </div>

      <div className="obs-toolbar">
        <Input
          allowClear
          prefix={<SearchOutlined />}
          placeholder="搜索操作人或对象"
          aria-label="搜索操作人或对象"
          maxLength={100}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ width: 240 }}
        />
        <Select
          allowClear
          showSearch={{ optionFilterProp: 'label' }}
          aria-label="操作类型"
          placeholder="全部操作"
          style={{ width: 200 }}
          popupMatchSelectWidth={240}
          options={options}
          value={action}
          onChange={(v) => {
            setAction(v)
            setPage(1)
          }}
        />
        <Select
          aria-label="时间范围"
          style={{ width: 150 }}
          options={RANGES}
          value={range}
          onChange={(days) => {
            setRange(days)
            setSince(days ? new Date(Date.now() - days * 86_400_000).toISOString() : undefined)
            setPage(1)
          }}
        />
      </div>

      {query.isError ? (
        <Alert type="error" title="日志加载失败" />
      ) : !query.data ? (
        <Skeleton active paragraph={{ rows: 10 }} />
      ) : query.data.items.length === 0 ? (
        <div className="obs-empty">没有符合条件的记录。</div>
      ) : (
        <div className="obs-log" aria-busy={query.isPlaceholderData}>
          {byDay(query.data.items).map(([day, items]) => (
            <section key={day}>
              <h2>{day}</h2>
              <ol>
                {items.map((r) => (
                  <li key={r.id} className={r.action === 'auth.login_failed' ? 'bad' : ''}>
                    <time dateTime={r.created_at}>{clock(r.created_at)}</time>
                    <div>
                      <strong>{r.actor_name}</strong> {r.label}
                      {r.target_name && <b>{r.target_name}</b>}
                      {describe(r) && <small>{describe(r)}</small>}
                    </div>
                    <span>{r.ip}</span>
                  </li>
                ))}
              </ol>
            </section>
          ))}
          <Pagination
            hideOnSinglePage={query.data.total <= 20}
            current={page}
            pageSize={pageSize}
            total={query.data.total}
            showSizeChanger
            pageSizeOptions={[20, 50, 100]}
            onChange={(p, size) => {
              setPage(p)
              setPageSize(size)
            }}
          />
        </div>
      )}
    </div>
  )
}
