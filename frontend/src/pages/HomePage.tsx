import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Drawer, Input, Skeleton } from 'antd'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowUpOutlined } from '@ant-design/icons'
import { conversationsQueryKey } from '@/api/queryKeys'
import { api, modes, useLibraries } from '@/api/workspace'
import { DocStatus } from '@/components/DocStatus'
import { EvidenceButton } from '@/components/Evidence'
import { StatRow } from '@/components/StatRow'
import VerificationReport, {
  type Recalculation,
  type Verification,
} from '@/components/VerificationReport'
import { listConversations, listDocuments, listFacts } from '@/client/sdk.gen'
import { useAuthStore } from '@/stores/authStore'
import { formatTime } from '@/utils/format'

type Score = {
  recall?: number | null
  accuracy?: number | null
  mrr?: number | null
  refusal?: number | null
  latency: number | null
}
type Hit = { id: string; doc: string; rank: number; sources: string[]; score: number }
type Stage = { name: string; ms: number; hits: Hit[]; error?: boolean }
type Trace = {
  id: string
  at: string
  question: string
  mode: string
  route?: string
  cache: boolean
  latency: number
  first_ms?: number
  status: string
  refused: boolean
  tokens: number
  input: number
  output: number
  stages: Stage[]
  selected?: string[]
  verification?: Verification
  numbers?: Recalculation
}
type Overview = {
  local: boolean
  model: string
  docs: number
  chunks: number
  edges: number
  entities: number
  wiki: number
  latency: number | null
  p95: number | null
  modes: Record<string, number>
  daily: { date: string; count: number; tokens: number }[]
  tokens: number
  costs: number | null
  cache: number
  completed: number
  failures: number
  refused: number
  requests: number
  rows: Trace[]
}
type ExperimentsResp = {
  datasets: Record<string, number>
  items: {
    id: string
    status: string
    dataset: string
    paired?: boolean
    limit: number
    total: number
    summary: Record<string, Score>
  }[]
}

const TIERS = ['vector', 'hybrid', 'graph', 'agent'] as const
const STAGE_LABELS: Record<string, string> = {
  normalize_query: '上下文改写',
  route_query: '意图路由',
  plan_retrieval: '检索计划',
  retrieve: '召回总计',
  observe_context: '证据检查',
  rerank: '重排',
  expand: '上下文补充',
  judge_context: '上下文判定',
  recalculate: '数值重算',
  refuse: '拒答',
  generate: '生成',
  verify: '逐句核验',
  rrf: 'RRF 融合',
  vector: '向量',
  keyword: '正文',
  title: '标题',
  graph: '图谱与词条',
}

function fmtSec(ms: number | null | undefined) {
  if (ms == null) return '—'
  return `${(ms / 1000).toFixed(2)}s`
}

function fmtTokens(n: number) {
  if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`
  if (n >= 1000) return `${(n / 1000).toFixed(1)}K`
  return String(n)
}

function pct(v: number | null | undefined) {
  return v == null ? '—' : `${(v * 100).toFixed(1)}%`
}

function traceStatus(row: Trace): { tone: string; label: string } {
  if (row.status !== 'ok') {
    return row.status === 'error'
      ? { tone: 'bad', label: '出错' }
      : { tone: '', label: row.status === 'revoked' ? '权限变更' : '已中断' }
  }
  return row.refused ? { tone: 'warn', label: '没有依据' } : { tone: 'ok', label: '已回答' }
}

function InspectDrawer({ row, close }: { row: Trace; close: () => void }) {
  const [filter, setFilter] = useState('')
  return (
    <Drawer title="这次提问的处理过程" size="large" open onClose={close}>
      <h2 style={{ margin: '0 0 6px', fontSize: 18, fontWeight: 600 }}>{row.question}</h2>
      <p className="obs-sec-note" style={{ marginTop: 0 }}>
        {modes[row.mode] || row.mode}，总耗时 {fmtSec(row.latency)}，首次输出 {fmtSec(row.first_ms)}
        ，Token 输入 {row.input} 输出 {row.output}
        {row.cache ? '，来自缓存' : ''}
      </p>
      <Input.Search
        allowClear
        placeholder="按片段 ID 查它在每一步的排名"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        style={{ margin: '8px 0' }}
      />
      {row.stages.map((st, i) => {
        const hits = st.hits.filter((h) => h.id.includes(filter.trim()))
        return (
          <div key={i} style={{ padding: '10px 0', borderBottom: '1px solid var(--obs-border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: 'var(--obs-text-strong)' }}>
                {STAGE_LABELS[st.name] || st.name}
                {st.error && <span style={{ color: 'var(--obs-red)' }}>（失败，已跳过）</span>}
              </span>
              <span className="obs-sec-note">{fmtSec(st.ms)}</span>
            </div>
            {st.hits.length > 0 && (
              <details className="obs-disclosure" open={!!filter}>
                <summary>
                  {filter ? `${hits.length} / ` : ''}
                  {st.hits.length} 条候选
                </summary>
                {hits.map((h) => (
                  <div key={h.id} className="obs-line">
                    <span>
                      第 {h.rank} 名，{h.sources.map((x) => STAGE_LABELS[x] ?? x).join('、')}，得分{' '}
                      {h.score}
                      {row.selected?.includes(h.id) && (
                        <span style={{ color: 'var(--obs-ok)' }}>，已采用</span>
                      )}
                    </span>
                    <EvidenceButton chunkId={h.id} documentId={h.doc} />
                  </div>
                ))}
              </details>
            )}
          </div>
        )
      })}
      <VerificationReport verification={row.verification} numbers={row.numbers} />
    </Drawer>
  )
}

function AskBox() {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('')
  return (
    <form
      className="obs-ask"
      onSubmit={(e) => {
        e.preventDefault()
        if (question.trim()) navigate('/chat', { state: { question: question.trim() } })
      }}
    >
      <input
        aria-label="问题"
        placeholder="问点什么，比如“出差住宿能报多少”"
        maxLength={4000}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
      />
      <Button
        type="primary"
        htmlType="submit"
        className="obs-round"
        aria-label="提问"
        icon={<ArrowUpOutlined />}
        disabled={!question.trim()}
      />
    </form>
  )
}

export function HomePage() {
  const { current } = useLibraries()
  const admin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const [chosen, setChosen] = useState<Trace>()

  const overviewQuery = useQuery({
    queryKey: ['ops', 'overview'],
    queryFn: () => api<Overview>('ops/overview'),
    refetchInterval: 15000,
    staleTime: 0,
  })

  const expQuery = useQuery({
    queryKey: ['ops', 'experiments'],
    queryFn: () => api<ExperimentsResp>('ops/experiments'),
    enabled: admin,
    staleTime: 10000,
    refetchInterval: 15000,
  })

  const docsQuery = useQuery({
    queryKey: ['documents', 'home-preview'],
    queryFn: async () => (await listDocuments({ query: { page: 1, page_size: 5 } })).data!,
  })

  const conversationsQuery = useQuery({
    queryKey: [...conversationsQueryKey, 'home'],
    queryFn: async () => (await listConversations({ query: { page: 1, page_size: 20 } })).data!,
    enabled: !admin,
  })
  const conversations = (conversationsQuery.data?.items ?? [])
    .filter((c) => c.message_count > 0)
    .slice(0, 6)

  const graphQuery = useQuery({
    queryKey: ['knowledge', 'overview-center'],
    queryFn: () => api<{ nodes: [string, number][] }>('knowledge/graph'),
    refetchInterval: 30000,
  })

  const pendingQuery = useQuery({
    queryKey: ['knowledge', 'home-pending'],
    queryFn: async () => (await listFacts({ query: { page: 1, state: 'pending' } })).data!,
    enabled: admin,
  })

  const latestCompleted = useMemo(
    () => expQuery.data?.items.find((e) => e.status === 'completed'),
    [expQuery.data],
  )

  if (overviewQuery.isError) {
    return (
      <Alert
        type="error"
        title="首页数据加载失败"
        action={<Button onClick={() => overviewQuery.refetch()}>重试</Button>}
      />
    )
  }
  const d = overviewQuery.data
  if (!d) return <Skeleton active paragraph={{ rows: 8 }} />

  const tiers = latestCompleted?.summary
  const best = (key: 'accuracy' | 'recall' | 'mrr' | 'refusal') =>
    Math.max(...TIERS.map((t) => tiers?.[t]?.[key] ?? -1))
  const bestLatency = Math.min(...TIERS.map((t) => tiers?.[t]?.latency ?? Infinity))
  const answered = d.completed - d.refused
  const entities = (graphQuery.data?.nodes ?? []).slice(0, 8)
  const pending = pendingQuery.data?.total ?? 0

  return (
    <div>
      <header className="obs-hero">
        <h1>{current?.name}</h1>
        <p>
          {d.docs > 0
            ? `${d.docs} 份文档，${d.chunks.toLocaleString()} 个可检索的片段`
            : '还没有文档，上传后就可以提问'}
        </p>
        <AskBox />
      </header>

      {admin && (
        <StatRow
          items={[
            {
              label: '近 7 天提问',
              value: d.requests,
              sub: `已答 ${answered}，没有依据 ${d.refused}`,
            },
            {
              label: '平均耗时',
              value: fmtSec(d.latency),
              sub: `95% 在 ${fmtSec(d.p95)} 内`,
            },
            {
              label: 'Token',
              value: fmtTokens(d.tokens),
              sub: [
                d.costs != null && `约 ¥${d.costs.toFixed(d.costs < 1 ? 4 : 2)}`,
                d.requests > 0 && `缓存命中 ${((d.cache / d.requests) * 100).toFixed(0)}%`,
              ]
                .filter(Boolean)
                .join('，'),
            },
            { label: '出错或中断', value: d.failures, sub: '包括主动停止' },
          ]}
        />
      )}

      <div className="obs-columns">
        <div style={{ minWidth: 0 }}>
          {!admin && (
            <section className="obs-section">
              <div className="obs-sec-head">
                <h2 className="obs-sec-title">最近的对话</h2>
                <Link to="/chat" className="obs-sec-link">
                  全部对话
                </Link>
              </div>
              {conversations.map((c) => (
                <Link key={c.id} to="/chat" state={{ conversationId: c.id }} className="obs-row">
                  <span className="obs-row-title">{c.title}</span>
                  <span className="obs-sec-note" style={{ flexShrink: 0 }}>
                    {formatTime(c.updated_at)}
                  </span>
                </Link>
              ))}
              {conversations.length === 0 && (
                <div className="obs-empty">提过的问题会出现在这里。</div>
              )}
            </section>
          )}

          {admin && (
            <section className="obs-section">
              <div className="obs-sec-head">
                <h2 className="obs-sec-title">最近提问</h2>
                <Link to="/chat" className="obs-sec-link">
                  去提问
                </Link>
              </div>
              {d.rows.length === 0 ? (
                <div className="obs-empty">
                  还没有人提问。提问后可以在这里查看每一步的检索结果。
                </div>
              ) : (
                d.rows.slice(0, 7).map((row) => {
                  const status = traceStatus(row)
                  return (
                    <button key={row.id} className="obs-row" onClick={() => setChosen(row)}>
                      <div className="obs-row-main">
                        <div className="obs-row-title">{row.question}</div>
                        <div className="obs-row-meta">
                          {modes[row.mode] || row.mode}，{fmtSec(row.latency)}
                          {row.cache ? '，来自缓存' : ''}
                        </div>
                      </div>
                      <span className={`obs-status ${status.tone}`}>{status.label}</span>
                    </button>
                  )
                })
              )}
            </section>
          )}

          {admin && (
            <section className="obs-section">
              <div className="obs-sec-head">
                <h2 className="obs-sec-title">检索策略评测</h2>
                <Link to="/benchmark" className="obs-sec-link">
                  查看评测
                </Link>
              </div>
              {latestCompleted ? (
                <div className="obs-table-wrap">
                  <table className="obs-table">
                    <caption>
                      测试集 {latestCompleted.dataset}，每种策略 {latestCompleted.limit}{' '}
                      题，检索范围为
                      {latestCompleted.paired ? '配套文档' : '全库'}。加粗为该项最好成绩。
                    </caption>
                    <thead>
                      <tr>
                        <th>策略</th>
                        <th>回答准确</th>
                        <th>召回@5</th>
                        <th>MRR</th>
                        <th>拒答准确</th>
                        <th>平均耗时</th>
                      </tr>
                    </thead>
                    <tbody>
                      {TIERS.map((tier) => {
                        const s = tiers?.[tier]
                        const mark = (key: 'accuracy' | 'recall' | 'mrr' | 'refusal') =>
                          s?.[key] != null && s[key] === best(key) ? 'best' : undefined
                        return (
                          <tr key={tier}>
                            <td>{modes[tier]}</td>
                            <td className={mark('accuracy')}>{pct(s?.accuracy)}</td>
                            <td className={mark('recall')}>{pct(s?.recall)}</td>
                            <td className={mark('mrr')}>{s?.mrr?.toFixed(3) ?? '—'}</td>
                            <td className={mark('refusal')}>{pct(s?.refusal)}</td>
                            <td className={s?.latency === bestLatency ? 'best' : undefined}>
                              {fmtSec(s?.latency)}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="obs-empty">还没有完成的评测。</div>
              )}
            </section>
          )}
        </div>

        <div style={{ minWidth: 0 }}>
          {pending > 0 && (
            <section className="obs-section">
              <h2 className="obs-sec-title">待处理</h2>
              <Link to="/knowledge?state=pending" className="obs-row">
                <span className="obs-row-title">{pending} 条知识有冲突，等待审核</span>
              </Link>
            </section>
          )}

          <section className="obs-section">
            <div className="obs-sec-head">
              <h2 className="obs-sec-title">最近文档</h2>
              <Link to="/documents" className="obs-sec-link">
                全部文档
              </Link>
            </div>
            {(docsQuery.data?.items ?? []).map((doc) => (
              <Link key={doc.id} to={`/documents/${doc.id}`} className="obs-row">
                <div className="obs-row-main">
                  <div className="obs-row-title">{doc.name}</div>
                  <div className="obs-row-meta">
                    {doc.permission_tags?.length
                      ? `仅 ${doc.permission_tags.join('、')} 可见`
                      : '全员可见'}
                  </div>
                </div>
                <DocStatus status={doc.status} />
              </Link>
            ))}
            {docsQuery.data?.items.length === 0 && (
              <div className="obs-empty">还没有文档，先去上传一份。</div>
            )}
          </section>

          {admin && d.requests > 0 && (
            <section className="obs-section">
              <h2 className="obs-sec-title" style={{ marginBottom: 12 }}>
                检索策略分布
              </h2>
              {Object.entries(d.modes)
                .sort(([, a], [, b]) => b - a)
                .map(([mode, count]) => (
                  <div key={mode} style={{ marginBottom: 12, fontSize: 13 }}>
                    <div
                      style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 5 }}
                    >
                      <span>{modes[mode] ?? mode}</span>
                      <span style={{ color: 'var(--obs-muted)' }}>{count} 次</span>
                    </div>
                    <div className="obs-bar-track">
                      <div
                        className="obs-bar-fill"
                        style={{ width: `${d.requests ? (count / d.requests) * 100 : 0}%` }}
                      />
                    </div>
                  </div>
                ))}
            </section>
          )}

          {entities.length > 0 && (
            <section className="obs-section">
              <div className="obs-sec-head">
                <h2 className="obs-sec-title">关联最多的主题</h2>
                <Link to="/graph" className="obs-sec-link">
                  打开图谱
                </Link>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {entities.map(([name, count]) => (
                  <Link
                    key={name}
                    to={`/knowledge?topic=${encodeURIComponent(name)}`}
                    className="obs-pill"
                    title={`${name}，${count} 条关系`}
                  >
                    {name.length > 16 ? `${name.slice(0, 15)}…` : name}
                  </Link>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>

      {chosen && <InspectDrawer row={chosen} close={() => setChosen(undefined)} />}
    </div>
  )
}
