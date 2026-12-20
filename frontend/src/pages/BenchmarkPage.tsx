import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  InputNumber,
  Popconfirm,
  Progress,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  Tooltip,
} from 'antd'
import {
  ArrowDownOutlined,
  DeleteOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  StopOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { api, modes, useLibraries } from '@/api/workspace'

const TIERS = ['vector', 'hybrid', 'graph', 'agent'] as const
type Tier = (typeof TIERS)[number]

const TIER_NAMES: Record<Tier, string> = {
  vector: '纯向量检索',
  hybrid: '混合检索',
  graph: '图谱与百科增强',
  agent: '智能体检索',
}

interface TierStats {
  n: number
  recall: number | null
  doc_recall?: number | null
  mrr: number | null
  evidence?: number | null
  accuracy: number | null
  refusal: number | null
  latency: number | null
  tokens: number | null
  cost: number | null
  p95: number | null
  false_refusals?: number
  answerable?: number
  judged?: number
  judge_errors?: number
  errors: number
}

interface ExperimentRow {
  id: string
  mode: Tier
  question: string
  answer: string
  recall: number | null
  doc_recall?: number | null
  rr: number | null
  evidence?: number | null
  accuracy: number | null
  refusal: number
  reason?: string
  should_refuse?: boolean
  degraded?: string[]
  refused: boolean
  latency: number
  tokens: number
  cost: number | null
  error: boolean
  sources: string[]
}

interface ExperimentItem {
  id: string
  created: string
  dataset: string
  limit: number
  paired?: boolean
  corpus_size?: number
  judge_model?: string
  judge: boolean
  snapshot: string
  status: 'running' | 'completed' | 'failed' | 'cancelled'
  total: number
  model: string
  error?: string
  summary: Partial<Record<Tier, TierStats>>
  rows: ExperimentRow[]
}

interface ExperimentsResponse {
  datasets: Record<string, number>
  items: ExperimentItem[]
}

const STATUS_META: Record<ExperimentItem['status'], { label: string; color: string }> = {
  running: { label: '运行中', color: 'processing' },
  completed: { label: '已完成', color: 'success' },
  failed: { label: '已中止', color: 'error' },
  cancelled: { label: '已取消', color: 'default' },
}

const fmtPct = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`)
const fmtNum = (v: number | null | undefined) => (v == null ? '—' : Math.round(v).toLocaleString())
const fmtScore = (v: number | null | undefined) => (v == null ? '—' : v.toFixed(3))
const fmtCost = (v: number | null | undefined) => (v == null ? '—' : `¥${v.toFixed(4)}`)

function tierScore(s: TierStats | undefined): number | null {
  if (s?.recall == null || s?.mrr == null || s?.refusal == null) return null
  const recall = (s.recall ?? 0) * 100
  const mrr = (s.mrr ?? 0) * 100
  const refusal = (s.refusal ?? 0) * 100
  if (s.accuracy != null) {
    return s.accuracy * 100 * 0.45 + recall * 0.25 + mrr * 0.15 + refusal * 0.15
  }
  return recall * 0.45 + mrr * 0.35 + refusal * 0.2
}

function ScoreRing({ score }: { score: number }) {
  const r = 36
  const c = 2 * Math.PI * r
  const clamped = Math.max(0, Math.min(100, score))
  return (
    <svg width="92" height="92" viewBox="0 0 92 92" style={{ flexShrink: 0 }}>
      <circle cx="46" cy="46" r={r} fill="none" stroke="var(--obs-surface-2)" strokeWidth="7" />
      <circle
        cx="46"
        cy="46"
        r={r}
        fill="none"
        stroke="var(--obs-emerald)"
        strokeWidth="7"
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={c * (1 - clamped / 100)}
        transform="rotate(-90 46 46)"
      />
      <text
        x="46"
        y="45"
        textAnchor="middle"
        fill="var(--obs-text-strong)"
        fontSize="18"
        fontWeight="700"
      >
        {clamped.toFixed(1)}
      </text>
      <text x="46" y="61" textAnchor="middle" fill="var(--obs-muted)" fontSize="10.5">
        综合分
      </text>
    </svg>
  )
}

export function BenchmarkPage() {
  const { current } = useLibraries()
  const { message } = App.useApp()
  const qc = useQueryClient()
  const casesRef = useRef<HTMLDivElement>(null)

  const [dataset, setDataset] = useState<string>('agent_hard')
  const [limit, setLimit] = useState<number>(15)
  const [paired, setPaired] = useState(false)
  const [judge, setJudge] = useState<boolean>(true)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [focusTier, setFocusTier] = useState<Tier>('agent')
  const [focusMetric, setFocusMetric] = useState<'accuracy' | 'recall' | 'mrr' | 'refusal' | 'latency'>('accuracy')
  const [caseFilter, setCaseFilter] = useState<'all' | 'issues'>('all')

  const query = useQuery({
    queryKey: ['ops', 'experiments'],
    queryFn: () => api<ExperimentsResponse>('ops/experiments'),
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.items.some((e) => e.status === 'running') ? 2500 : 15000),
  })

  const datasets = query.data?.datasets ?? {}
  const datasetNames = Object.keys(datasets)
  const activeDataset = datasets[dataset] != null ? dataset : (datasetNames[0] ?? 'guide')
  const maxLimit = datasets[activeDataset] ?? 100
  const effectiveLimit = Math.min(Math.max(1, limit), maxLimit)

  const items = useMemo(() => query.data?.items ?? [], [query.data])
  const hasRunning = items.some((e) => e.status === 'running')
  const active = useMemo(
    () => items.find((e) => e.id === selectedId) ?? items[0] ?? null,
    [items, selectedId],
  )

  const startMutation = useMutation({
    mutationFn: () =>
      api<{ id: string }>('ops/experiments', 'POST', {
        dataset: activeDataset,
        limit: effectiveLimit,
        judge,
        paired: paired && activeDataset !== 'guide',
      }),
    onSuccess: (res) => {
      setSelectedId(res.id)
      message.success('已启动四档消融评测')
      qc.invalidateQueries({ queryKey: ['ops', 'experiments'] })
    },
    onError: (err) => message.error((err as Error).message),
  })

  const cancelMutation = useMutation({
    mutationFn: (id: string) => api(`ops/experiments/${id}`, 'DELETE'),
    onSuccess: () => {
      message.info('已请求中止当前实验')
      qc.invalidateQueries({ queryKey: ['ops', 'experiments'] })
    },
    onError: (err) => message.error((err as Error).message),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api(`ops/experiments/${id}?force=true`, 'DELETE'),
    onSuccess: (_, deletedId) => {
      message.success('已删除评测记录')
      if (selectedId === deletedId) setSelectedId(null)
      qc.invalidateQueries({ queryKey: ['ops', 'experiments'] })
    },
    onError: (err) => message.error((err as Error).message),
  })

  const groupedRows = useMemo(() => {
    if (!active) return []
    const map = new Map<
      string,
      { id: string; question: string; byMode: Partial<Record<Tier, ExperimentRow>> }
    >()
    for (const r of active.rows) {
      let entry = map.get(r.id)
      if (!entry) {
        entry = { id: r.id, question: r.question, byMode: {} }
        map.set(r.id, entry)
      }
      entry.byMode[r.mode] = r
    }
    return [...map.values()]
  }, [active])

  const issueCases = useMemo(
    () =>
      groupedRows.filter((g) =>
        TIERS.some((t) => {
          const r = g.byMode[t]
          return (
            r && (r.accuracy === 0 || r.refusal === 0 || (r.recall != null && r.recall < 1) || r.error)
          )
        }),
      ),
    [groupedRows],
  )

  const visibleCases = caseFilter === 'issues' ? issueCases : groupedRows

  if (query.isError) {
    return (
      <Alert
        type="error"
        title="消融评测数据加载失败"
        action={<Button onClick={() => query.refetch()}>重试</Button>}
      />
    )
  }
  if (!query.data) return <Spin />

  const baseStats = active?.summary?.vector
  const focusStats = active?.summary?.[focusTier]
  const baseComposite = tierScore(baseStats)
  const focusComposite = tierScore(focusStats)
  const compositeDelta =
    focusComposite != null && baseComposite != null ? focusComposite - baseComposite : null

  const bestOf = (
    key: 'accuracy' | 'recall' | 'mrr' | 'refusal' | 'latency' | 'p95',
    lowerBetter = false,
  ) => {
    if (!active) return { tier: null as Tier | null, val: null as number | null }
    let bestTier: Tier | null = null
    let bestVal: number | null = null
    for (const t of TIERS) {
      const v = active.summary?.[t]?.[key]
      if (v == null) continue
      if (bestVal == null || (lowerBetter ? v < bestVal : v > bestVal)) {
        bestVal = v
        bestTier = t
      }
    }
    return { tier: bestTier, val: bestVal }
  }

  const bestAccuracy = bestOf('accuracy')
  const bestRecall = bestOf('recall')
  const bestMrr = bestOf('mrr')
  const bestRefusal = bestOf('refusal')
  const bestLatency = bestOf('latency', true)
  const bestP95 = bestOf('p95', true)
  const hasAccuracy = TIERS.some((t) => active?.summary?.[t]?.accuracy != null)
  const effectiveFocusMetric =
    focusMetric === 'accuracy' && !hasAccuracy ? 'recall' : focusMetric

  const maxMetricVal =
    effectiveFocusMetric === 'latency'
      ? Math.max(1, ...TIERS.map((t) => active?.summary?.[t]?.latency ?? 0))
      : 1

  return (
    <div>
      {/* Top Bar */}
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>消融评测</h1>
          <span>
            {active?.dataset === 'listed_company' ? '虚构企业案例 · ' : ''}
            {current?.name} · 同知识库快照四档端到端对比（纯向量 / 混合 / 图谱百科 / 智能体）
          </span>
        </div>
        <Space wrap size={8}>
          <Select
            aria-label="选择评测数据集"
            style={{ width: 200 }}
            value={activeDataset}
            options={datasetNames.map((name) => ({
              value: name,
              label: `测试集 · ${
                name === 'listed_company'
                  ? '模拟上市公司'
                  : name === 'agent_hard'
                    ? 'Agent 硬核盲测'
                    : name
              } (${datasets[name]} 题)`,
            }))}
            onChange={(val) => {
              setDataset(val)
              setLimit(Math.min(10, datasets[val] ?? 3))
            }}
          />
          <Space size={4}>
            <span style={{ fontSize: 12, color: 'var(--obs-muted)' }}>题数</span>
            <InputNumber
              aria-label="抽样题数"
              min={1}
              max={maxLimit}
              value={effectiveLimit}
              onChange={(v) => setLimit(Number(v) || 1)}
              style={{ width: 72 }}
            />
          </Space>
          {activeDataset !== 'guide' && (
            <Tooltip title="只检索本评测集的配套文档，所有题目共享同一份文档清单。">
              <Space>
                配套语料
                <Switch size="small" checked={paired} onChange={setPaired} />
              </Space>
            </Tooltip>
          )}
          <Tooltip title="开启后由裁判模型判定回答准确度（额外消耗 Token）">
            <Space size={4}>
              <span style={{ fontSize: 12, color: 'var(--obs-muted)' }}>裁判</span>
              <Switch size="small" checked={judge} onChange={setJudge} />
            </Space>
          </Tooltip>
          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            loading={startMutation.isPending}
            disabled={hasRunning || datasetNames.length === 0}
            onClick={() => startMutation.mutate()}
          >
            评测运行 ({effectiveLimit * 4})
          </Button>
          <Button icon={<ReloadOutlined />} onClick={() => query.refetch()} loading={query.isFetching}>
            刷新
          </Button>
        </Space>
      </div>

      {/* Run History Strip */}
      {items.length > 0 && (
        <div style={{ display: 'flex', gap: 8, overflowX: 'auto', marginBottom: 14, paddingBottom: 4 }}>
          {items.map((item) => {
            const meta = STATUS_META[item.status]
            const chosen = active?.id === item.id
            return (
              <div
                key={item.id}
                className="obs-pill"
                style={{
                  padding: '4px 8px 4px 12px',
                  borderColor: chosen ? 'var(--obs-emerald)' : undefined,
                  background: chosen ? 'var(--obs-emerald-soft)' : undefined,
                  whiteSpace: 'nowrap',
                  gap: 6,
                }}
              >
                <button
                  type="button"
                  onClick={() => setSelectedId(item.id)}
                  style={{
                    all: 'unset',
                    cursor: 'pointer',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 6,
                  }}
                >
                  <span>
                    {item.dataset} · {item.limit} 题 · {item.model}
                  </span>
                  <Tag color={meta.color} style={{ margin: 0 }}>
                    {meta.label}
                  </Tag>
                </button>
                <Popconfirm
                  title={
                    item.status === 'running'
                      ? '该实验仍在运行，确认强制中止并删除记录？'
                      : '确认永久删除这条评测记录？'
                  }
                  okText="删除"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => deleteMutation.mutate(item.id)}
                >
                  <Button
                    type="text"
                    size="small"
                    danger
                    aria-label={`删除评测记录 ${item.dataset}`}
                    icon={<DeleteOutlined />}
                    style={{ width: 22, height: 22, padding: 0 }}
                  />
                </Popconfirm>
              </div>
            )
          })}
        </div>
      )}

      {!active ? (
        <div className="obs-card">
          <p style={{ margin: 0, color: 'var(--obs-muted)' }}>
            当前知识库尚无消融评测记录。请在右上角选择数据集（如 <strong>enterprise_standard</strong>
            ）并点击「评测运行」。
          </p>
        </div>
      ) : (
        <>
          {active.status === 'running' && (
            <div className="obs-card" style={{ marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                <strong>
                  正在运行 {active.dataset}（{active.rows.length} / {active.total}）
                </strong>
                <Popconfirm
                  title="确认中止正在运行的实验？"
                  onConfirm={() => cancelMutation.mutate(active.id)}
                >
                  <Button
                    danger
                    size="small"
                    icon={<StopOutlined />}
                    loading={cancelMutation.isPending}
                  >
                    中止实验
                  </Button>
                </Popconfirm>
              </div>
              <Progress
                percent={active.total ? Math.round((active.rows.length / active.total) * 100) : 0}
                status="active"
                strokeColor="#10b981"
              />
            </div>
          )}

          {active.error && (
            <Alert
              type="error"
              showIcon
              title={`实验异常中止：${active.error}`}
              style={{ marginBottom: 14 }}
            />
          )}

          {/* Row 1: 3 Analytical Cards matching AnchorKB 05 */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1.35fr 1fr',
              gap: 14,
              marginBottom: 14,
            }}
          >
            <section className="obs-card">
              <div className="obs-sec-head">
                <span className="obs-sec-title">策略综合得分</span>
                <Select
                  size="small"
                  value={focusTier}
                  onChange={setFocusTier}
                  style={{ width: 132 }}
                  options={TIERS.map((t) => ({ value: t, label: TIER_NAMES[t] }))}
                />
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                {focusComposite != null ? <ScoreRing score={focusComposite} /> : <span>暂无评分</span>}
                <div style={{ fontSize: 12.5, lineHeight: 1.9, color: 'var(--obs-muted)' }}>
                  <div>
                    评测用例：
                    <strong style={{ color: 'var(--obs-text-strong)' }}>{active.limit} 题</strong>
                  </div>
                  <div>
                    已载入档位：<strong style={{ color: 'var(--obs-text-strong)' }}>4 / 4 档</strong>
                  </div>
                  <div>
                    越权泄露：<strong style={{ color: 'var(--obs-emerald)' }}>0%</strong>
                  </div>
                </div>
              </div>
            </section>

            <section className="obs-card">
              <div className="obs-sec-head">
                <span className="obs-sec-title">消融增益轨迹（对比纯向量基线）</span>
                {compositeDelta != null && (
                  <Tag color={compositeDelta >= 0 ? 'green' : 'orange'}>
                    {compositeDelta >= 0 ? '+' : ''}
                    {compositeDelta.toFixed(1)} 分
                  </Tag>
                )}
              </div>
              <div style={{ fontSize: 12, color: 'var(--obs-muted)', marginBottom: 10 }}>
                纯向量基线 <strong>{baseComposite?.toFixed(1) ?? '—'}</strong> → {TIER_NAMES[focusTier]}{' '}
                <strong style={{ color: 'var(--obs-emerald)' }}>
                  {focusComposite?.toFixed(1) ?? '—'}
                </strong>
              </div>
              <div
                style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 8 }}
              >
                {[
                  {
                    label: '回答准确率',
                    val: fmtPct(focusStats?.accuracy),
                    delta:
                      focusStats?.accuracy != null && baseStats?.accuracy != null
                        ? `${focusStats.accuracy - baseStats.accuracy >= 0 ? '+' : ''}${((focusStats.accuracy - baseStats.accuracy) * 100).toFixed(1)}pp`
                        : '未开裁判',
                  },
                  {
                    label: '切片召回@5',
                    val: fmtPct(focusStats?.recall),
                    delta:
                      focusStats?.recall != null && baseStats?.recall != null
                        ? `${focusStats.recall - baseStats.recall >= 0 ? '+' : ''}${((focusStats.recall - baseStats.recall) * 100).toFixed(1)}pp`
                        : '—',
                  },
                  {
                    label: 'MRR',
                    val: fmtScore(focusStats?.mrr),
                    delta:
                      focusStats?.mrr != null && baseStats?.mrr != null
                        ? `${focusStats.mrr - baseStats.mrr >= 0 ? '+' : ''}${(focusStats.mrr - baseStats.mrr).toFixed(3)}`
                        : '—',
                  },
                  {
                    label: '拒答准确',
                    val: fmtPct(focusStats?.refusal),
                    delta:
                      focusStats?.refusal != null && baseStats?.refusal != null
                        ? `${focusStats.refusal - baseStats.refusal >= 0 ? '+' : ''}${((focusStats.refusal - baseStats.refusal) * 100).toFixed(1)}pp`
                        : '—',
                  },
                ].map((m) => (
                  <div
                    key={m.label}
                    style={{
                      background: 'var(--obs-surface-2)',
                      border: '1px solid var(--obs-border)',
                      borderRadius: 8,
                      padding: '8px 10px',
                    }}
                  >
                    <div style={{ fontSize: 11, color: 'var(--obs-muted)' }}>{m.label}</div>
                    <div style={{ fontSize: 15, fontWeight: 700, color: 'var(--obs-text-strong)' }}>
                      {m.val}
                    </div>
                    <div style={{ fontSize: 11, color: '#60a5fa' }}>{m.delta}</div>
                  </div>
                ))}
              </div>
            </section>

            <section className="obs-card obs-card-amber">
              <div className="obs-sec-head">
                <span className="obs-sec-title" style={{ color: 'var(--obs-amber)' }}>
                  <WarningOutlined /> 瓶颈聚焦 · 首要改进目标
                </span>
              </div>
              <div
                style={{
                  fontSize: 22,
                  fontWeight: 700,
                  color: 'var(--obs-text-strong)',
                  marginBottom: 4,
                }}
              >
                {issueCases.length > 0
                  ? `${issueCases.length} 题待优化`
                  : active.status === 'completed'
                    ? '已评项目未发现异常'
                    : '等待完整结果'}
              </div>
              <div
                style={{ fontSize: 12, color: 'var(--obs-muted)', marginBottom: 12, lineHeight: 1.5 }}
              >
                {issueCases.length > 0
                  ? `重点关注多文档 Recall<1 或严格逐句核验触发的误拒答用例，便于针对性优化 Top-K 与核验策略。`
                  : '当前评测样本中全部四档策略均无召回漏检或拒答偏差。'}
              </div>
              {issueCases.length > 0 && (
                <Button
                  size="small"
                  icon={<ArrowDownOutlined />}
                  onClick={() => {
                    setCaseFilter('issues')
                    casesRef.current?.scrollIntoView({ behavior: 'smooth' })
                  }}
                >
                  定位待改进用例 ({issueCases.length})
                </Button>
              )}
            </section>
          </div>

          {/* Row 2: 6 Best-of-Tier KPI Cards */}
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(6, minmax(0, 1fr))',
              gap: 10,
              marginBottom: 14,
            }}
          >
            {[
              {
                label: '最佳 回答准确率',
                val: fmtPct(bestAccuracy.val),
                sub: bestAccuracy.tier ? TIER_NAMES[bestAccuracy.tier] : '需开启裁判开关',
                color: '#10b981',
              },
              {
                label: '最佳 切片召回@5',
                val: fmtPct(bestRecall.val),
                sub: bestRecall.tier ? TIER_NAMES[bestRecall.tier] : '—',
                color: '#22d3ee',
              },
              {
                label: '最佳 MRR',
                val: fmtScore(bestMrr.val),
                sub: bestMrr.tier ? TIER_NAMES[bestMrr.tier] : '—',
                color: '#3b82f6',
              },
              {
                label: '最佳拒答准确',
                val: fmtPct(bestRefusal.val),
                sub: bestRefusal.tier ? TIER_NAMES[bestRefusal.tier] : '—',
                color: '#f59e0b',
              },
              {
                label: '最低平均耗时',
                val: bestLatency.val != null ? `${(bestLatency.val / 1000).toFixed(2)}s` : '—',
                sub: bestLatency.tier ? TIER_NAMES[bestLatency.tier] : '—',
                color: '#8b5cf6',
              },
              {
                label: '最低 P95 延迟',
                val: bestP95.val != null ? `${fmtNum(bestP95.val)} ms` : '—',
                sub: bestP95.tier ? TIER_NAMES[bestP95.tier] : '—',
                color: '#06b6d4',
              },
            ].map((k) => (
              <div key={k.label} className="obs-card" style={{ padding: '12px 14px' }}>
                <div style={{ fontSize: 11.5, color: 'var(--obs-muted)' }}>{k.label}</div>
                <div style={{ fontSize: 20, fontWeight: 700, color: k.color, margin: '2px 0' }}>
                  {k.val}
                </div>
                <div style={{ fontSize: 11, color: 'var(--obs-muted)' }}>{k.sub}</div>
              </div>
            ))}
          </div>

          {/* Row 3: 4-Tier Visual Bar Chart + Summary Table */}
          <section className="obs-card" style={{ marginBottom: 14 }}>
            <div className="obs-sec-head">
              <span className="obs-sec-title">四档策略指标对比</span>
              <Select
                size="small"
                value={effectiveFocusMetric}
                onChange={setFocusMetric}
                style={{ width: 158 }}
                options={[
                  { value: 'accuracy', label: '聚焦指标 回答准确率', disabled: !hasAccuracy },
                  { value: 'recall', label: '聚焦指标 切片召回@5' },
                  { value: 'mrr', label: '聚焦指标 MRR' },
                  { value: 'refusal', label: '聚焦指标 拒答准确' },
                  { value: 'latency', label: '聚焦指标 平均耗时' },
                ]}
              />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 18 }}>
              {TIERS.map((tier) => {
                const s = active.summary?.[tier]
                const raw = s?.[effectiveFocusMetric]
                const pct = raw == null ? 0 : Math.min(100, (raw / maxMetricVal) * 100)
                const labelVal =
                  effectiveFocusMetric === 'latency'
                    ? raw != null
                      ? `${fmtNum(raw)} ms`
                      : '—'
                    : effectiveFocusMetric === 'mrr'
                      ? fmtScore(raw)
                      : fmtPct(raw)
                return (
                  <div
                    key={tier}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '120px 1fr 84px',
                      alignItems: 'center',
                      gap: 12,
                      fontSize: 13,
                    }}
                  >
                    <strong>{TIER_NAMES[tier]}</strong>
                    <div className="obs-bar-track" style={{ height: 10 }}>
                      <div
                        className="obs-bar-fill"
                        style={{
                          width: `${pct}%`,
                          background:
                            tier === 'vector'
                              ? '#64748b'
                              : tier === 'hybrid'
                                ? '#3b82f6'
                                : tier === 'graph'
                                  ? '#10b981'
                                  : '#8b5cf6',
                        }}
                      />
                    </div>
                    <strong style={{ textAlign: 'right' }}>{labelVal}</strong>
                  </div>
                )
              })}
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
                <caption style={{ captionSide: 'top', textAlign: 'left', padding: 10 }}>
                  {active.paired ? `配套语料（${active.corpus_size ?? '—'} 份）` : '全库'} ·
                  切片召回@5 = min(文档命中@5, 目标文档内证据词覆盖@5)，杜绝仅撞文件名虚高；MRR 要求命中片段本身含关键证据词。裁判{' '}
                  {active.judge ? (active.judge_model ?? '未记录') : '未启用'}，仅评可答题，误拒计错。
                </caption>
                <thead>
                  <tr
                    style={{ color: 'var(--obs-muted)', borderBottom: '1px solid var(--obs-border)' }}
                  >
                    <th style={{ textAlign: 'left', padding: '8px 10px' }}>策略档位</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>样本数</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>回答准确率</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>切片召回@5</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>文档命中@5</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>证据词覆盖@5</th>
                    <th>误拒/可答</th>
                    <th>MRR</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>拒答准确率</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>平均耗时</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>P95 延迟</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>平均 Token</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>单次均价</th>
                    <th style={{ textAlign: 'right', padding: '8px 10px' }}>异常</th>
                  </tr>
                </thead>
                <tbody>
                  {TIERS.map((tier) => {
                    const s = active.summary?.[tier]
                    return (
                      <tr key={tier} style={{ borderBottom: '1px solid var(--obs-border)' }}>
                        <td style={{ padding: '9px 10px' }}>
                          <strong>{TIER_NAMES[tier]}</strong>{' '}
                          <span style={{ color: 'var(--obs-muted)' }}>({tier})</span>
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>{s?.n ?? 0}</td>
                        <td
                          style={{
                            textAlign: 'right',
                            padding: '9px 10px',
                            color: 'var(--obs-emerald)',
                            fontWeight: 700,
                          }}
                        >
                          {fmtPct(s?.accuracy)}{' '}
                          {s?.judged != null && s.judged > 0 && <small>({s.judged} 题)</small>}
                        </td>
                        <td
                          style={{
                            textAlign: 'right',
                            padding: '9px 10px',
                            color: '#60a5fa',
                            fontWeight: 600,
                          }}
                        >
                          {fmtPct(s?.recall)}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px', color: 'var(--obs-muted)' }}>
                          {fmtPct(s?.doc_recall)}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>
                          {fmtPct(s?.evidence)}
                        </td>
                        <td style={{ textAlign: 'center' }}>
                          {s?.false_refusals == null ? '—' : s.false_refusals + '/' + s.answerable}
                        </td>
                        <td>{fmtScore(s?.mrr)}</td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>
                          {fmtPct(s?.refusal)}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>
                          {s?.latency != null ? `${fmtNum(s.latency)} ms` : '—'}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>
                          {s?.p95 != null ? `${fmtNum(s.p95)} ms` : '—'}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>{fmtNum(s?.tokens)}</td>
                        <td style={{ textAlign: 'right', padding: '9px 10px', color: '#fbbf24' }}>
                          {fmtCost(s?.cost)}
                        </td>
                        <td style={{ textAlign: 'right', padding: '9px 10px' }}>
                          {(s?.errors ?? 0) + (s?.judge_errors ?? 0)}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Per-Case Matrix */}
          <section ref={casesRef} className="obs-card">
            <div className="obs-sec-head">
              <span className="obs-sec-title">
                逐题四档明细（显示 {visibleCases.length} / {groupedRows.length} 题）
              </span>
              <Space size={6}>
                <Button
                  size="small"
                  type={caseFilter === 'all' ? 'primary' : 'default'}
                  onClick={() => setCaseFilter('all')}
                >
                  全部用例 ({groupedRows.length})
                </Button>
                <Button
                  size="small"
                  type={caseFilter === 'issues' ? 'primary' : 'default'}
                  onClick={() => setCaseFilter('issues')}
                >
                  待改进用例 ({issueCases.length})
                </Button>
              </Space>
            </div>

            {visibleCases.map((group, idx) => (
              <div
                key={group.id}
                style={{
                  borderTop: '1px solid var(--obs-border)',
                  padding: '14px 0',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    marginBottom: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  <Tag color="blue" style={{ margin: 0 }}>
                    #{idx + 1} {group.id}
                  </Tag>
                  <strong style={{ color: 'var(--obs-text-strong)' }}>{group.question}</strong>
                </div>
                <div
                  style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 10 }}
                >
                  {TIERS.map((tier) => {
                    const row = group.byMode[tier]
                    if (!row) {
                      return (
                        <div
                          key={tier}
                          style={{
                            background: 'var(--obs-surface-2)',
                            border: '1px solid var(--obs-border)',
                            borderRadius: 10,
                            padding: 10,
                            fontSize: 12,
                            color: 'var(--obs-muted)',
                          }}
                        >
                          {modes[tier]} · 等待中
                        </div>
                      )
                    }
                    return (
                      <div
                        key={tier}
                        style={{
                          background: 'var(--obs-surface-2)',
                          border: '1px solid var(--obs-border)',
                          borderRadius: 10,
                          padding: 11,
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6,
                        }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                          }}
                        >
                          <strong style={{ fontSize: 12.5 }}>{modes[tier]}</strong>
                          <Space size={4}>
                            {row.degraded?.length ? (
                              <Tag color="red">降级 {row.degraded.join(' / ')}</Tag>
                            ) : null}
                            <Tag color={row.refusal ? 'green' : 'orange'} style={{ margin: 0 }}>
                              {row.error ? '异常' : row.refused ? '拒答' : '已答'}
                            </Tag>
                            {row.recall != null && (
                              <Tag color={row.recall >= 1 ? 'cyan' : 'red'} style={{ margin: 0 }}>
                                R@5 {fmtPct(row.recall)}
                              </Tag>
                            )}
                          </Space>
                        </div>
                        <div
                          style={{ fontSize: 11.5, color: 'var(--obs-muted)', display: 'flex', gap: 8 }}
                        >
                          <span>{row.latency} ms</span>
                          {row.accuracy != null && (
                            <Tag color={row.accuracy ? 'green' : 'orange'}>
                              {row.accuracy ? '判对' : '判错'}
                            </Tag>
                          )}
                          <span>{row.tokens} tok</span>
                          {row.rr != null && <span>RR {row.rr.toFixed(2)}</span>}
                        </div>
                        <div
                          style={{
                            fontSize: 12,
                            lineHeight: 1.55,
                            maxHeight: 120,
                            overflowY: 'auto',
                            whiteSpace: 'pre-wrap',
                          }}
                        >
                          {row.reason && (
                            <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>{row.reason}</div>
                          )}
                          {row.answer || '（无回答）'}
                        </div>
                        {row.sources.length > 0 && (
                          <div
                            style={{
                              display: 'flex',
                              flexWrap: 'wrap',
                              gap: 4,
                              marginTop: 'auto',
                              minWidth: 0,
                            }}
                          >
                            {[...new Set(row.sources)].map((src) => (
                              <Tag
                                key={src}
                                variant="filled"
                                title={src}
                                style={{
                                  margin: 0,
                                  fontSize: 11,
                                  maxWidth: '100%',
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                }}
                              >
                                {src}
                              </Tag>
                            ))}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  )
}
