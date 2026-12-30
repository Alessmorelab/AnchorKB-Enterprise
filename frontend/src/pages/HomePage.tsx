import { useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Skeleton } from 'antd'
import { conversationsQueryKey, feedbackKey } from '@/api/queryKeys'
import { api, modes } from '@/api/workspace'
import { SeaChart, type SeaChartHandle } from '@/chart/SeaChart'
import { type Calm, daysSince, placeDocs, shortTitle, type Sounding } from '@/chart/soundings'
import { suggestQuestions } from '@/chat/messages'
import { listConversations, listDocuments, listFacts, listFeedback } from '@/client/sdk.gen'
import type { DocumentRead } from '@/client/types.gen'
import { AskBox } from '@/components/AskBox'
import { DocStatus } from '@/components/DocStatus'
import { StatRow } from '@/components/StatRow'
import { type Trace, TraceDrawer } from '@/components/TraceDrawer'
import { useAuthStore } from '@/stores/authStore'
import { formatCost, formatCount, formatSeconds, formatTime } from '@/utils/format'
import { useNarrow } from '@/utils/useNarrow'

type Overview = {
  docs: number
  chunks: number
  latency: number | null
  p95: number | null
  tokens: number
  costs: number | null
  cache: number
  completed: number
  failures: number
  refused: number
  requests: number
  rows: Trace[]
}

/** 海图中央留给提问框的水面 */
const CALM: Calm = { x: 0.5, y: 0.52, rx: 0.27, ry: 0.36 }
/** 手机上文字占满宽度，只在四角留一点海岸 */
const NARROW_CALM: Calm = { x: 0.5, y: 0.5, rx: 0.72, ry: 0.44 }
const NARROW_COAST: Sounding[] = [
  { x: 0.02, y: 0.03, weight: 1.05, spread: 0.12 },
  { x: 1, y: 0.13, weight: 1, spread: 0.075 },
  { x: 0.98, y: 0.93, weight: 1.05, spread: 0.13 },
  { x: 0, y: 0.99, weight: 0.8, spread: 0.12 },
]
const none: DocumentRead[] = []

export function HomePage() {
  const admin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const documents = useQuery({
    queryKey: ['documents', 'home-chart'],
    queryFn: async () => (await listDocuments({ query: { page: 1, page_size: 100 } })).data!,
    staleTime: 60_000,
  })
  const items = documents.data?.items ?? none
  const recent = useMemo(
    () => [...items].sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
    [items],
  )

  return (
    <div className="obs-home">
      <Sea docs={recent} total={documents.data?.total} />
      <div className="obs-shore">
        {admin ? <AdminBoard docs={recent} data={documents.data} /> : <StaffBoard docs={recent} />}
      </div>
    </div>
  )
}

/** 资料海图：每份文档是一个测深点，最近更新的几份是岛屿。点开即可查看。 */
function Sea({ docs, total }: { docs: DocumentRead[]; total?: number }) {
  const navigate = useNavigate()
  const chart = useRef<SeaChartHandle>(null)
  const sea = useRef<HTMLElement>(null)
  const ready = useMemo(() => docs.filter((d) => d.status === 'ready'), [docs])
  const placed = useMemo(() => placeDocs(ready, CALM), [ready])
  const narrow = useNarrow()
  const suggestions = useMemo(() => suggestQuestions(ready.map((d) => d.name)), [ready])

  const stir = (el: HTMLElement) => {
    const box = el.getBoundingClientRect()
    const area = sea.current!.getBoundingClientRect()
    chart.current?.ripple(
      (box.left + box.width / 2 - area.left) / area.width,
      (box.top + box.height / 2 - area.top) / area.height,
    )
  }

  return (
    <section className="obs-sea" ref={sea}>
      <SeaChart
        ref={chart}
        points={narrow ? NARROW_COAST : placed}
        calm={narrow ? NARROW_CALM : CALM}
        className="obs-sea-chart"
      />
      <div className="obs-soundings" aria-hidden="true">
        {placed.map(({ item, island, x, y }) => {
          const days = daysSince(item.updated_at)
          return (
            <Link
              key={item.id}
              to={`/documents/${item.id}`}
              viewTransition
              tabIndex={-1}
              className={island ? 'island' : undefined}
              style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
            >
              {island ? shortTitle(item.name, 11) : days}
              <span className={x > 0.72 ? 'left' : undefined}>
                <b>{shortTitle(item.name, 40)}</b>
                {days ? `${days} 天前更新` : '今天更新'}
              </span>
            </Link>
          )
        })}
      </div>
      <div className="obs-sea-center">
        <h1>想查什么？</h1>
        <AskBox onStir={stir} />
        <p>
          {total
            ? `在你能看的 ${total} 份资料里找答案，每句话都能点回原文。`
            : total === 0
              ? '还没有资料，上传后就可以提问。'
              : ' '}
        </p>
        {suggestions.length > 0 && (
          <div className="obs-tries">
            {suggestions.slice(0, 2).map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => navigate('/chat', { state: { question: q }, viewTransition: true })}
              >
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
      {placed.length > 0 && (
        <div className="obs-sea-key">岛屿是最近更新的资料，数字是距上次更新的天数</div>
      )}
    </section>
  )
}

function RecentDocs({ docs }: { docs: DocumentRead[] }) {
  return (
    <section>
      <div className="obs-sec-head">
        <h2 className="obs-sec-title">最近更新</h2>
        <Link to="/documents" className="obs-sec-link" viewTransition>
          全部文档
        </Link>
      </div>
      {docs.slice(0, 6).map((doc) => (
        <Link key={doc.id} to={`/documents/${doc.id}`} className="obs-row" viewTransition>
          <span className="obs-row-title">{shortTitle(doc.name, 60)}</span>
          {doc.status === 'ready' ? (
            <span className="obs-row-side">{formatTime(doc.updated_at).split(' ')[0]}</span>
          ) : (
            <DocStatus status={doc.status} />
          )}
        </Link>
      ))}
      {docs.length === 0 && <div className="obs-empty">上传的文档会出现在这里。</div>}
    </section>
  )
}

function StaffBoard({ docs }: { docs: DocumentRead[] }) {
  const { data } = useQuery({
    queryKey: [...conversationsQueryKey, 'home'],
    queryFn: async () => (await listConversations({ query: { page: 1, page_size: 20 } })).data!,
  })
  const conversations = (data?.items ?? []).filter((c) => c.message_count > 0).slice(0, 6)
  return (
    <div className="obs-columns">
      <section>
        <div className="obs-sec-head">
          <h2 className="obs-sec-title">接着问</h2>
          <Link to="/chat" className="obs-sec-link" viewTransition>
            全部对话
          </Link>
        </div>
        {conversations.map((c) => (
          <Link
            key={c.id}
            to="/chat"
            state={{ conversationId: c.id }}
            className="obs-row"
            viewTransition
          >
            <span className="obs-row-title">{c.title}</span>
            <span className="obs-row-side">{formatTime(c.updated_at)}</span>
          </Link>
        ))}
        {data && conversations.length === 0 && (
          <div className="obs-empty">提过的问题会留在这里，随时可以接着问。</div>
        )}
      </section>
      <RecentDocs docs={docs} />
    </div>
  )
}

function traceStatus(row: Trace): { tone: string; label: string } {
  if (row.status !== 'ok') {
    return row.status === 'error'
      ? { tone: 'bad', label: '出错' }
      : { tone: '', label: row.status === 'revoked' ? '权限变更' : '已中断' }
  }
  return row.refused ? { tone: 'warn', label: '没有依据' } : { tone: 'ok', label: '已回答' }
}

function AdminBoard({
  docs,
  data,
}: {
  docs: DocumentRead[]
  data?: { status_counts?: Record<string, number> }
}) {
  const [chosen, setChosen] = useState<Trace>()
  const overview = useQuery({
    queryKey: ['ops', 'overview'],
    queryFn: () => api<Overview>('ops/overview'),
    refetchInterval: 15_000,
    staleTime: 0,
  })
  const pending = useQuery({
    queryKey: ['knowledge', 'home-pending'],
    queryFn: async () => (await listFacts({ query: { page: 1, state: 'pending' } })).data!.total,
  })
  const feedback = useQuery({
    queryKey: [...feedbackKey, 'open-count'],
    queryFn: async () =>
      (await listFeedback({ query: { rating: 'down', resolved: false, page_size: 1 } })).data!
        .total,
  })

  if (overview.isError) {
    return (
      <Alert
        type="error"
        title="运行数据加载失败"
        action={<Button onClick={() => overview.refetch()}>重试</Button>}
      />
    )
  }
  const d = overview.data
  if (!d) return <Skeleton active paragraph={{ rows: 6 }} />

  const todo = [
    { to: '/knowledge?state=pending', count: pending.data ?? 0, label: '新旧资料说法不一致，等你选定' },
    { to: '/feedback', count: feedback.data ?? 0, label: '回答被标记为没有帮助' },
    { to: '/documents', count: data?.status_counts?.failed ?? 0, label: '文档处理失败' },
  ].filter((t) => t.count > 0)

  return (
    <>
      <div className="obs-columns">
        <section>
          <div className="obs-sec-head">
            <h2 className="obs-sec-title">大家在问</h2>
            <span className="obs-sec-note">点开看每一步怎么处理的</span>
          </div>
          {d.rows.slice(0, 7).map((row) => {
            const status = traceStatus(row)
            return (
              <button key={row.id} className="obs-row" onClick={() => setChosen(row)}>
                <span className="obs-row-title">{row.question}</span>
                <span className="obs-row-side">
                  {modes[row.mode] || row.mode}，{formatSeconds(row.latency)}
                </span>
                <span className={`obs-status ${status.tone}`}>{status.label}</span>
              </button>
            )
          })}
          {d.rows.length === 0 && <div className="obs-empty">还没有人提问。</div>}
        </section>
        <div>
          <section className="obs-todo">
            <h2 className="obs-sec-title">等你处理</h2>
            {todo.map((t) => (
              <Link key={t.to} to={t.to} className="obs-row" viewTransition>
                <b>{t.count}</b>
                <span className="obs-row-title">{t.label}</span>
              </Link>
            ))}
            {todo.length === 0 && <div className="obs-empty">没有需要处理的事。</div>}
          </section>
          <RecentDocs docs={docs} />
        </div>
      </div>
      <h2 className="obs-sec-title" style={{ margin: '44px 0 14px' }}>
        近 7 天
      </h2>
      <StatRow
        items={[
          {
            label: '提问',
            value: formatCount(d.requests),
            sub: `已答 ${d.completed - d.refused}，没有依据 ${d.refused}`,
            to: '/usage',
          },
          {
            label: '平均耗时',
            value: formatSeconds(d.latency),
            sub: `95% 在 ${formatSeconds(d.p95)}内`,
          },
          {
            label: '模型费用',
            value: formatCost(d.costs),
            sub: `${formatCount(d.tokens)} Token`,
          },
          { label: '出错或中断', value: d.failures, sub: '包括主动停止' },
        ]}
      />
      {chosen && <TraceDrawer row={chosen} close={() => setChosen(undefined)} />}
    </>
  )
}
