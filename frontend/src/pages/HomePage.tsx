import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Drawer, Input, Select, Spin, Tag } from 'antd'
import { Link } from 'react-router-dom'
import {
  ApartmentOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  CompassOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FilterOutlined,
  LineChartOutlined,
  MessageOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons'
import { api, modes, useLibraries } from '@/api/workspace'
import { EvidenceButton } from '@/components/Evidence'
import { listDocuments, listFacts } from '@/client/sdk.gen'
import { useAuthStore } from '@/stores/authStore'

type Stats = {
  n: number
  recall?: number | null
  accuracy?: number | null
  mrr?: number | null
  refusal?: number | null
  latency: number | null
  p95: number | null
  tokens: number | null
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
  verification?: {
    checks: { index: number; supported: boolean; reason: string }[]
    missing: string[]
  }
}
type Overview = {
  local: boolean
  model: string
  docs: number
  chunks: number
  edges: number
  entities: number
  wiki: number
  stats: Stats
  modes: Record<string, Stats>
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
    summary: Record<string, Stats>
  }[]
}

const TIERS = ['vector', 'hybrid', 'graph', 'agent'] as const
const TIER_LABELS: Record<string, string> = {
  vector: '纯向量检索',
  hybrid: '混合检索',
  graph: '图谱增强',
  agent: '智能体检索',
}
const STAGE_LABELS: Record<string, string> = {
  normalize_query: '上下文改写',
  route_query: '意图路由',
  plan_retrieval: '检索计划',
  retrieve: '召回总计',
  observe_context: '证据检查',
  rerank: '重排',
  expand: '上下文补充',
  judge_context: '上下文判定',
  refuse: '拒答',
  generate: '生成',
  verify: '逐句核验',
  rrf: 'RRF 融合',
  vector: '向量',
  keyword: '正文',
  title: '标题',
  graph: '图谱与 Wiki',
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

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const safe = values.length >= 2 ? values : [0, ...values, 0]
  const max = Math.max(1, ...safe)
  const w = 220
  const h = 30
  const pts = safe.map((v, i) => {
    const x = (i / Math.max(1, safe.length - 1)) * w
    const y = h - 3 - (v / max) * (h - 6)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  })
  const area = `0,${h} ${pts.join(' ')} ${w},${h}`
  const gradId = `sp-${color.replace('#', '')}`
  return (
    <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', height: 28, marginTop: 6 }}>
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.32" />
          <stop offset="100%" stopColor={color} stopOpacity="0.02" />
        </linearGradient>
      </defs>
      <polygon points={area} fill={`url(#${gradId})`} />
      <polyline points={pts.join(' ')} fill="none" stroke={color} strokeWidth="1.8" />
    </svg>
  )
}

function RadialGauge({ score }: { score: number }) {
  const r = 34
  const c = 2 * Math.PI * r
  const clamped = Math.max(0, Math.min(100, score))
  const offset = c * (1 - clamped / 100)
  return (
    <svg width="86" height="86" viewBox="0 0 86 86" style={{ flexShrink: 0 }}>
      <circle cx="43" cy="43" r={r} fill="none" stroke="var(--obs-surface-2)" strokeWidth="7" />
      <circle
        cx="43"
        cy="43"
        r={r}
        fill="none"
        stroke="var(--obs-emerald)"
        strokeWidth="7"
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={offset}
        transform="rotate(-90 43 43)"
      />
      <text
        x="43"
        y="42"
        textAnchor="middle"
        fill="var(--obs-text-strong)"
        fontSize="17"
        fontWeight="700"
      >
        {clamped.toFixed(1)}
      </text>
      <text x="43" y="57" textAnchor="middle" fill="var(--obs-muted)" fontSize="10">
        综合分
      </text>
    </svg>
  )
}

function MiniGraph({ center, neighbors }: { center: string; neighbors: string[] }) {
  const palette = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#06b6d4', '#ec4899']
  const shown = neighbors.slice(0, 10)
  return (
    <div className="obs-graph-canvas" style={{ height: 186 }}>
      <svg viewBox="0 0 360 186" style={{ width: '100%', height: '100%' }}>
        {shown.map((name, idx) => {
          const angle = (idx / Math.max(1, shown.length)) * Math.PI * 2 - Math.PI / 2
          const rx = idx % 2 === 0 ? 118 : 78
          const ry = idx % 2 === 0 ? 66 : 48
          const x = 180 + Math.cos(angle) * rx
          const y = 93 + Math.sin(angle) * ry
          const color = palette[idx % palette.length]
          return (
            <g key={name + idx}>
              <line
                x1="180"
                y1="93"
                x2={x}
                y2={y}
                stroke="rgba(16,185,129,0.4)"
                strokeWidth="1.2"
                strokeDasharray="3 3"
              />
              <circle cx={x} cy={y} r={idx % 2 === 0 ? 9 : 7} fill={color} opacity="0.88" />
              <title>{name}</title>
            </g>
          )
        })}
        <circle cx="180" cy="93" r="17" fill="#2563eb" stroke="#93c5fd" strokeWidth="2.5" />
        <text x="180" y="128" textAnchor="middle" fill="var(--obs-text)" fontSize="11" fontWeight="600">
          {center.length > 14 ? center.slice(0, 13) + '…' : center}
        </text>
      </svg>
    </div>
  )
}

function InspectDrawer({ row, close }: { row: Trace; close: () => void }) {
  const [filter, setFilter] = useState('')
  return (
    <Drawer title="检索透视 · 阶段候选与逐句核验" size="large" open onClose={close}>
      <h3 style={{ marginTop: 0 }}>{row.question}</h3>
      <p style={{ color: 'var(--obs-muted)', fontSize: 13 }}>
        {modes[row.mode] || row.mode} · 路由 {row.route || 'original'} · 耗时 {row.latency} ms ·
        首次输出 {row.first_ms ?? '—'} ms · Token {row.input}/{row.output}
        {row.cache ? ' · 命中缓存' : ''}
      </p>
      <Input.Search
        allowClear
        placeholder="输入切片 ID，追踪各阶段排名与落选位置"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        style={{ marginBottom: 14 }}
      />
      {row.stages.map((st, i) => {
        const hits = st.hits.filter((h) => h.id.includes(filter.trim()))
        return (
          <div
            key={i}
            style={{
              padding: '10px 0',
              borderBottom: '1px solid var(--obs-border)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
              <strong>
                {STAGE_LABELS[st.name] || st.name}
                {st.error ? ' · 已降级' : ''}
              </strong>
              <span style={{ color: 'var(--obs-muted)' }}>{st.ms} ms</span>
            </div>
            {st.hits.length > 0 && (
              <details open={!!filter} style={{ marginTop: 6 }}>
                <summary style={{ cursor: 'pointer', fontSize: 12, color: 'var(--obs-muted)' }}>
                  {filter ? `${hits.length} / ` : ''}
                  {st.hits.length} 条候选
                </summary>
                {hits.map((h) => (
                  <div
                    key={h.id}
                    style={{
                      padding: '6px 8px',
                      marginTop: 6,
                      borderRadius: 6,
                      background: 'var(--obs-surface-2)',
                      fontSize: 12,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                    }}
                  >
                    <div>
                      #{h.rank} · {h.sources.join(' + ')} · {h.score}{' '}
                      {row.selected?.includes(h.id) && <Tag color="green">入选</Tag>}
                    </div>
                    <EvidenceButton chunkId={h.id} documentId={h.doc} />
                  </div>
                ))}
              </details>
            )}
          </div>
        )
      })}
      {row.verification && (
        <div style={{ marginTop: 16 }}>
          <h4>逐句核验</h4>
          {row.verification.checks.map((c) => (
            <p key={c.index} style={{ fontSize: 13 }}>
              <Tag color={c.supported ? 'green' : 'red'}>第 {c.index} 句</Tag>
              {c.reason}
            </p>
          ))}
          {row.verification.missing.map((m) => (
            <Alert key={m} type="warning" title={`未覆盖 · ${m}`} style={{ marginBottom: 6 }} />
          ))}
        </div>
      )}
    </Drawer>
  )
}

export function HomePage() {
  const { current } = useLibraries()
  const admin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const [chosen, setChosen] = useState<Trace>()
  const [qualityTier, setQualityTier] = useState<(typeof TIERS)[number]>('agent')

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

  const graphQuery = useQuery({
    queryKey: ['knowledge', 'overview-center'],
    queryFn: () => api<{ nodes: [string, number][] }>('knowledge/graph'),
    refetchInterval: 30000,
  })
  const center = graphQuery.data?.nodes[0]?.[0]
  const factsQuery = useQuery({
    queryKey: ['knowledge', 'home-preview', center],
    enabled: !!center,
    queryFn: async () =>
      (await listFacts({ query: { page: 1, state: 'active', topic: center } })).data!,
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

  const graphPreview = useMemo(() => {
    const items = factsQuery.data?.items ?? []
    const edges = items.filter((f) => f.relation !== '摘录')
    const neighbors = [
      ...new Set(
        edges
          .filter((f) => f.subject === center || f.target === center)
          .map((f) => (f.subject === center ? f.target : f.subject)),
      ),
    ]
    return { center: center ?? current?.name ?? '知识图谱', neighbors }
  }, [factsQuery.data, current?.name, center])

  if (overviewQuery.isError) {
    return (
      <Alert
        type="error"
        title="工作台遥测数据加载失败"
        action={<Button onClick={() => overviewQuery.refetch()}>重试</Button>}
      />
    )
  }
  const d = overviewQuery.data
  if (!d) return <Spin />

  const evalCount = latestCompleted
    ? TIERS.reduce((sum, t) => sum + (latestCompleted.summary?.[t]?.n ?? 0), 0)
    : 0
  const answerRate = d.completed ? (((d.completed - d.refused) / d.completed) * 100).toFixed(1) : null
  const tierSummary = latestCompleted?.summary?.[qualityTier]
  const accuracyVal = tierSummary?.accuracy == null ? null : tierSummary.accuracy * 100
  const recallVal = tierSummary?.recall == null ? null : tierSummary.recall * 100
  const mrrVal = tierSummary?.mrr == null ? null : tierSummary.mrr * 100
  const refusalVal = tierSummary?.refusal == null ? null : tierSummary.refusal * 100
  const compositeScore =
    recallVal != null && mrrVal != null && refusalVal != null
      ? accuracyVal != null
        ? accuracyVal * 0.45 + recallVal * 0.25 + mrrVal * 0.15 + refusalVal * 0.15
        : recallVal * 0.45 + mrrVal * 0.35 + refusalVal * 0.2
      : null

  const pipelineStages = [
    { name: '权限门禁', sub: 'SQL 行级隔离', icon: <SafetyCertificateOutlined />, color: '#3b82f6' },
    { name: '意图路由', sub: '策略智能分流', icon: <CompassOutlined />, color: '#6366f1' },
    { name: '混合检索', sub: '向量+全文+图谱', icon: <SearchOutlined />, color: '#8b5cf6' },
    { name: '证据评分', sub: 'Rerank 精排', icon: <FilterOutlined />, color: '#f59e0b' },
    { name: '引用生成', sub: '锚定原文出处', icon: <FileSearchOutlined />, color: '#06b6d4' },
    { name: '句级核引', sub: '防幻觉兜底', icon: <CheckCircleOutlined />, color: '#10b981' },
  ]

  const refreshAll = () => {
    overviewQuery.refetch()
    if (admin) expQuery.refetch()
    docsQuery.refetch()
    graphQuery.refetch()
    if (center) factsQuery.refetch()
  }

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>工作台总览</h1>
          <span>
            {current?.name} {current?.name.includes('星图数科') ? '（模拟企业）' : ''} · 近 7 天最近
            1,000 次请求 · UTC（模型：{d.model}）
          </span>
        </div>
        <Button icon={<ReloadOutlined />} onClick={refreshAll} loading={overviewQuery.isFetching}>
          刷新
        </Button>
      </div>

      {/* Row 1: 5 KPI Sparkline Cards */}
      <div className="obs-kpi-grid">
        <div className="obs-kpi-card">
          <div className="obs-kpi-top">
            <span
              className="obs-kpi-icon"
              style={{ background: 'rgba(59,130,246,0.16)', color: '#60a5fa' }}
            >
              <MessageOutlined />
            </span>
            近 7 天问答
          </div>
          <div className="obs-kpi-val">{d.requests}</div>
          <div className="obs-kpi-sub">
            完成 {d.completed} 次 · 拒答 {d.refused} 次
          </div>
          <Sparkline values={d.daily.map((x) => x.count)} color="#3b82f6" />
        </div>

        <div className="obs-kpi-card">
          <div className="obs-kpi-top">
            <span
              className="obs-kpi-icon"
              style={{ background: 'rgba(139,92,246,0.16)', color: '#a78bfa' }}
            >
              <ClockCircleOutlined />
            </span>
            端到端平均耗时
          </div>
          <div className="obs-kpi-val">{fmtSec(d.stats.latency)}</div>
          <div className="obs-kpi-sub">P95 {fmtSec(d.stats.p95)}</div>
          <Sparkline
            values={d.rows
              .slice(0, 10)
              .reverse()
              .map((r) => r.latency)}
            color="#8b5cf6"
          />
        </div>

        <div className="obs-kpi-card">
          <div className="obs-kpi-top">
            <span
              className="obs-kpi-icon"
              style={{ background: 'rgba(245,158,11,0.16)', color: '#fbbf24' }}
            >
              <ThunderboltOutlined />
            </span>
            近 7 天对话 Token
          </div>
          <div className="obs-kpi-val">{fmtTokens(d.tokens)}</div>
          <div className="obs-kpi-sub">
            {d.costs != null ? `费用 ¥${d.costs.toFixed(4)} · ` : ''}缓存命中{' '}
            {d.requests ? `${((d.cache / d.requests) * 100).toFixed(0)}%` : '—'}
          </div>
          <Sparkline values={d.daily.map((x) => x.tokens)} color="#f59e0b" />
        </div>

        <div className="obs-kpi-card">
          <div className="obs-kpi-top">
            <span
              className="obs-kpi-icon"
              style={{ background: 'rgba(16,185,129,0.16)', color: '#34d399' }}
            >
              <SafetyCertificateOutlined />
            </span>
            异常与中断
          </div>
          <div className="obs-kpi-val">{d.failures}</div>
          <div className="obs-kpi-sub">含请求异常、撤权与断流</div>
        </div>

        <Link to="/documents" className="obs-kpi-card">
          <div className="obs-kpi-top">
            <span
              className="obs-kpi-icon"
              style={{ background: 'rgba(6,182,212,0.16)', color: '#22d3ee' }}
            >
              <DatabaseOutlined />
            </span>
            已编译知识资产
          </div>
          <div className="obs-kpi-val">{d.docs} 份</div>
          <div className="obs-kpi-sub">
            {d.chunks.toLocaleString()} 切片 · {d.entities.toLocaleString()} 实体 ·{' '}
            {d.edges.toLocaleString()} 关系
          </div>
        </Link>
      </div>

      {/* Row 2: Pipeline + 4-Tier Comparison (Left) & Quality Gauge + Distribution (Right) */}
      <div className="obs-mid-grid">
        <section className="obs-card">
          <div className="obs-sec-head">
            <div className="obs-sec-title">
              <ApartmentOutlined style={{ color: '#60a5fa' }} />
              RAG 推理管道与四档策略实测
            </div>
            <span style={{ fontSize: 12, color: 'var(--obs-muted)' }}>
              {latestCompleted
                ? latestCompleted.dataset +
                  (latestCompleted.paired ? '（配套语料）' : '（全库）') +
                  ' · ' +
                  evalCount +
                  ' 次评测'
                : '暂无已完成评测'}
            </span>
          </div>

          <div className="obs-pipeline">
            {pipelineStages.map((s) => (
              <div key={s.name} className="obs-stage">
                <div className="obs-stage-icon" style={{ background: `${s.color}24`, color: s.color }}>
                  {s.icon}
                </div>
                <div className="obs-stage-name">{s.name}</div>
                <div className="obs-stage-count">{d.requests}</div>
                <div className="obs-stage-sub">{s.sub}</div>
              </div>
            ))}
          </div>

          <div className="obs-tier-row obs-tier-head">
            <span>检索策略档位</span>
            <span>切片召回@5</span>
            <span style={{ textAlign: 'right' }}>回答准确</span>
            <span style={{ textAlign: 'right' }}>切片召回</span>
            <span style={{ textAlign: 'right' }}>平均耗时</span>
            <span style={{ textAlign: 'right' }}>P95 耗时</span>
          </div>
          {TIERS.map((tier) => {
            const bench = latestCompleted?.summary?.[tier]
            const recall = bench?.recall != null ? bench.recall * 100 : null
            const acc = bench?.accuracy != null ? bench.accuracy * 100 : null
            const avgMs = bench?.latency
            const p95Ms = bench?.p95
            return (
              <div key={tier} className={`obs-tier-row ${tier === 'agent' ? 'highlight' : ''}`}>
                <strong style={{ color: tier === 'agent' ? 'var(--obs-emerald)' : undefined }}>
                  {TIER_LABELS[tier]}
                </strong>
                <div className="obs-bar-track">
                  <div className="obs-bar-fill" style={{ width: `${acc ?? recall ?? 0}%` }} />
                </div>
                <strong style={{ textAlign: 'right', color: 'var(--obs-emerald)' }}>
                  {acc != null ? `${acc.toFixed(1)}%` : '—'}
                </strong>
                <span style={{ textAlign: 'right', color: 'var(--obs-muted)' }}>
                  {recall != null ? `${recall.toFixed(1)}%` : '—'}
                </span>
                <span style={{ textAlign: 'right' }}>{fmtSec(avgMs)}</span>
                <span style={{ textAlign: 'right', color: 'var(--obs-muted)' }}>{fmtSec(p95Ms)}</span>
              </div>
            )
          })}

          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              marginTop: 12,
              paddingTop: 10,
              borderTop: '1px solid var(--obs-border)',
              fontSize: 12,
              color: 'var(--obs-muted)',
            }}
          >
            <span>
              {accuracyVal != null
                ? '回答准确 45% · 切片召回 25% · MRR 15% · 拒答判断 15%'
                : '切片召回 45% · MRR 35% · 拒答判断 20%'}
              {latestCompleted ? `（最近实验：${latestCompleted.dataset}）` : ''}
            </span>
            {admin && (
              <Link to="/benchmark" className="obs-sec-link" style={{ color: '#60a5fa' }}>
                查看消融评测 ›
              </Link>
            )}
          </div>
        </section>

        <section className="obs-card">
          <div className="obs-sec-head">
            <div className="obs-sec-title">
              <LineChartOutlined style={{ color: '#34d399' }} />
              检索质量与策略分布
            </div>
            <Select
              size="small"
              value={qualityTier}
              onChange={setQualityTier}
              style={{ width: 112 }}
              options={TIERS.map((t) => ({ value: t, label: TIER_LABELS[t] }))}
            />
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 18 }}>
            {compositeScore == null ? <span>暂无评分</span> : <RadialGauge score={compositeScore} />}
            <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              {[
                {
                  label: '回答准确率',
                  val:
                    accuracyVal != null
                      ? `${accuracyVal.toFixed(1)}%`
                      : answerRate == null
                        ? '—'
                        : `${answerRate}%`,
                  pct: accuracyVal ?? Number(answerRate),
                  color: '#10b981',
                },
                {
                  label: '切片召回@5',
                  val: recallVal == null ? '—' : `${recallVal.toFixed(1)}%`,
                  pct: recallVal,
                  color: '#22d3ee',
                },
                {
                  label: 'MRR',
                  val: mrrVal == null ? '—' : (mrrVal / 100).toFixed(3),
                  pct: mrrVal,
                  color: '#3b82f6',
                },
                {
                  label: '拒答判断',
                  val: refusalVal == null ? '—' : `${refusalVal.toFixed(1)}%`,
                  pct: refusalVal,
                  color: '#f59e0b',
                },
              ].map((m) => (
                <div key={m.label}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                    <span style={{ color: 'var(--obs-muted)' }}>{m.label}</span>
                    <strong>{m.val}</strong>
                  </div>
                  <div className="obs-bar-track" style={{ marginTop: 4 }}>
                    <div
                      className="obs-bar-fill"
                      style={{ width: `${Math.min(100, m.pct ?? 0)}%`, background: m.color }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div
            style={{
              paddingTop: 12,
              borderTop: '1px solid var(--obs-border)',
            }}
          >
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: 12,
                marginBottom: 10,
              }}
            >
              <strong>真实问答策略分布</strong>
              <span style={{ color: 'var(--obs-muted)' }}>{d.requests} 次追踪</span>
            </div>
            {TIERS.map((t, idx) => {
              const count = d.modes[t]?.n ?? 0
              const pct = d.requests ? (count / d.requests) * 100 : 0
              const colors = ['#64748b', '#3b82f6', '#10b981', '#8b5cf6']
              return (
                <div key={t} style={{ marginBottom: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                    <span style={{ color: 'var(--obs-muted)' }}>{TIER_LABELS[t]}</span>
                    <span>
                      {count} 次 ({pct.toFixed(1)}%)
                    </span>
                  </div>
                  <div className="obs-bar-track" style={{ marginTop: 3 }}>
                    <div
                      className="obs-bar-fill"
                      style={{ width: `${pct}%`, background: colors[idx] }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        </section>
      </div>

      {/* Row 3: Audit Feed + Mini Graph Preview + Compiled Docs & Pending Approvals */}
      <div className="obs-bot-grid">
        <section className="obs-card">
          <div className="obs-sec-head">
            <div className="obs-sec-title">
              <SafetyCertificateOutlined style={{ color: '#60a5fa' }} />
              近期问答与拒答审计
            </div>
            <Link to="/chat" className="obs-sec-link">
              前往问答 ›
            </Link>
          </div>
          {d.rows.length === 0 ? (
            <p style={{ color: 'var(--obs-muted)', fontSize: 12.5 }}>
              暂无近期问答记录，前往「智能问答」提问后可在此点击查看检索透视。
            </p>
          ) : (
            d.rows.slice(0, 4).map((row) => (
              <button key={row.id} className="obs-audit-row" onClick={() => setChosen(row)}>
                <div style={{ minWidth: 0 }}>
                  <div className="obs-audit-q">{row.question}</div>
                  <div className="obs-audit-meta">
                    {TIER_LABELS[row.mode] || row.mode} · {fmtSec(row.latency)} · {row.tokens} tok
                  </div>
                </div>
                <span className={`obs-pill ${row.refused ? 'obs-pill-amber' : 'obs-pill-emerald'}`}>
                  {row.refused ? '已拒答' : '已核引'}
                </span>
              </button>
            ))
          )}
        </section>

        <section className="obs-card">
          <div className="obs-sec-head">
            <div className="obs-sec-title">
              <ApartmentOutlined style={{ color: '#34d399' }} />
              单库知识图谱预览
            </div>
            <Link to="/graph" className="obs-sec-link">
              全屏图谱 ›
            </Link>
          </div>
          <MiniGraph center={graphPreview.center} neighbors={graphPreview.neighbors} />
        </section>

        <section className="obs-card">
          <div className="obs-sec-head">
            <div className="obs-sec-title">
              <FileTextOutlined style={{ color: '#a78bfa' }} />
              文档编译与待审批
            </div>
            <Link to="/knowledge?state=pending" style={{ textDecoration: 'none' }}>
              <span className="obs-pill obs-pill-amber">
                待审批 {pendingQuery.data?.total ?? 0} 项 ›
              </span>
            </Link>
          </div>
          {(docsQuery.data?.items ?? []).slice(0, 4).map((doc) => {
            const ext = doc.name.split('.').pop()?.toUpperCase() || 'DOC'
            return (
              <Link
                key={doc.id}
                to={`/documents/${doc.id}`}
                className="obs-audit-row"
                style={{ textDecoration: 'none' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                  <Tag
                    color={ext === 'PDF' ? 'volcano' : ext === 'DOCX' ? 'blue' : 'cyan'}
                    style={{ margin: 0, flexShrink: 0 }}
                  >
                    {ext}
                  </Tag>
                  <div style={{ minWidth: 0 }}>
                    <div className="obs-audit-q">{doc.name}</div>
                    <div className="obs-audit-meta">
                      v{doc.version} ·{' '}
                      {doc.permission_tags?.length ? doc.permission_tags.join(' / ') : '公开'}
                    </div>
                  </div>
                </div>
                <span
                  style={{
                    fontSize: 12,
                    color: doc.status === 'ready' ? 'var(--obs-emerald)' : 'var(--obs-amber)',
                    flexShrink: 0,
                  }}
                >
                  {doc.status === 'ready' ? '已编译' : doc.status}
                </span>
              </Link>
            )
          })}
        </section>
      </div>

      {chosen && <InspectDrawer row={chosen} close={() => setChosen(undefined)} />}
    </div>
  )
}
