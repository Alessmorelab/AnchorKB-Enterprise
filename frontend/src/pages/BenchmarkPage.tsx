import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  InputNumber,
  Popconfirm,
  Progress,
  Segmented,
  Select,
  Skeleton,
  Switch,
  Tooltip,
} from 'antd'
import { DeleteOutlined, ReloadOutlined } from '@ant-design/icons'
import { api, modes } from '@/api/workspace'

const TIERS = ['vector', 'hybrid', 'graph', 'agent'] as const
type Tier = (typeof TIERS)[number]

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

const STATUS_LABELS: Record<ExperimentItem['status'], string> = {
  running: '运行中',
  completed: '已完成',
  failed: '失败',
  cancelled: '已取消',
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

const METRICS = [
  { value: 'accuracy', label: '回答准确' },
  { value: 'recall', label: '召回@5' },
  { value: 'mrr', label: 'MRR' },
  { value: 'refusal', label: '拒答准确' },
  { value: 'latency', label: '平均耗时' },
] as const
type Metric = (typeof METRICS)[number]['value']

const DATASET_NAMES: Record<string, string> = {
  listed_company: '模拟上市公司',
  agent_hard: '智能体难题',
  scope_math: '范围与计算',
}
const datasetName = (name: string) => DATASET_NAMES[name] ?? name

const fmtSec = (ms: number | null | undefined) => (ms == null ? '—' : `${(ms / 1000).toFixed(2)}s`)

function fmtMetric(metric: Metric, v: number | null | undefined) {
  if (metric === 'latency') return fmtSec(v)
  return metric === 'mrr' ? fmtScore(v) : fmtPct(v)
}

function caseStatus(row: ExperimentRow): { tone: string; label: string } {
  if (row.error) return { tone: 'bad', label: '出错' }
  const label = row.refused ? '拒答' : '已答'
  if (row.accuracy != null) return { tone: row.accuracy ? 'ok' : 'bad', label: `${label}，${row.accuracy ? '判对' : '判错'}` }
  return { tone: row.refusal ? 'ok' : 'bad', label }
}

export function BenchmarkPage() {
  const { message } = App.useApp()
  const qc = useQueryClient()

  const [dataset, setDataset] = useState<string>('agent_hard')
  const [limit, setLimit] = useState<number>(15)
  const [paired, setPaired] = useState(false)
  const [judge, setJudge] = useState<boolean>(true)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [focusMetric, setFocusMetric] = useState<Metric>('accuracy')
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
      message.success('评测已开始')
      qc.invalidateQueries({ queryKey: ['ops', 'experiments'] })
    },
    onError: (err) => message.error((err as Error).message),
  })

  const cancelMutation = useMutation({
    mutationFn: (id: string) => api(`ops/experiments/${id}`, 'DELETE'),
    onSuccess: () => {
      message.info('正在停止')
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
        title="评测数据加载失败"
        action={<Button onClick={() => query.refetch()}>重试</Button>}
      />
    )
  }
  if (!query.data) return <Skeleton active paragraph={{ rows: 8 }} />

  const statOf = (tier: Tier, key: 'accuracy' | 'recall' | 'mrr' | 'refusal' | 'latency' | 'p95') =>
    active?.summary?.[tier]?.[key] ?? null
  /** 该项最好的成绩；全部相同时不标，避免整列加粗 */
  const bestMark = (
    tier: Tier,
    key: 'accuracy' | 'recall' | 'mrr' | 'refusal' | 'latency' | 'p95',
  ) => {
    const values = TIERS.map((t) => statOf(t, key)).filter((v) => v != null)
    const v = statOf(tier, key)
    if (v == null || new Set(values).size < 2) return undefined
    const best = key === 'latency' || key === 'p95' ? Math.min(...values) : Math.max(...values)
    return v === best ? 'best' : undefined
  }

  const hasAccuracy = TIERS.some((t) => statOf(t, 'accuracy') != null)
  const metric: Metric = focusMetric === 'accuracy' && !hasAccuracy ? 'recall' : focusMetric
  const metricMax =
    metric === 'latency' ? Math.max(1, ...TIERS.map((t) => statOf(t, 'latency') ?? 0)) : 1

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>策略评测</h1>
          <span>同一批题、同一份知识库，分别用四种检索策略各答一遍，比较准确率、速度和费用。</span>
        </div>
        <Button icon={<ReloadOutlined />} onClick={() => query.refetch()} loading={query.isFetching}>
          刷新
        </Button>
      </div>

      <div className="obs-toolbar" style={{ marginTop: 0, columnGap: 18 }}>
        <Select
          aria-label="评测集"
          style={{ width: 220 }}
          value={activeDataset}
          options={datasetNames.map((name) => ({
            value: name,
            label: `${datasetName(name)}（${datasets[name]} 题）`,
          }))}
          onChange={(val) => {
            setDataset(val)
            setLimit(Math.min(10, datasets[val] ?? 3))
          }}
        />
        <label>
          抽取{' '}
          <InputNumber
            aria-label="抽取题数"
            min={1}
            max={maxLimit}
            value={effectiveLimit}
            onChange={(v) => setLimit(Number(v) || 1)}
            style={{ width: 72 }}
          />{' '}
          题
        </label>
        {activeDataset !== 'guide' && (
          <Tooltip title="只检索这个评测集配套的文档，不检索库里的其他文档">
            <label>
              <Switch size="small" checked={paired} onChange={setPaired} /> 只用配套文档
            </label>
          </Tooltip>
        )}
        <Tooltip title="由另一个模型判断回答对不对，会多用一些 Token">
          <label>
            <Switch size="small" checked={judge} onChange={setJudge} /> 判断对错
          </label>
        </Tooltip>
        <Button
          type="primary"
          loading={startMutation.isPending}
          disabled={hasRunning || datasetNames.length === 0}
          onClick={() => startMutation.mutate()}
        >
          开始评测（{effectiveLimit * TIERS.length} 次提问）
        </Button>
      </div>

      {!active ? (
        <div className="obs-empty">还没有评测记录。选好评测集后点「开始评测」。</div>
      ) : (
        <>
          <div className="obs-toolbar" style={{ marginTop: 36 }}>
            <span className="obs-sec-note">查看记录</span>
            <Select
              aria-label="评测记录"
              value={active.id}
              onChange={setSelectedId}
              popupMatchSelectWidth={false}
              style={{ minWidth: 340 }}
              options={items.map((item) => ({
                value: item.id,
                label: `${new Date(item.created).toLocaleString('zh-CN', {
                  dateStyle: 'short',
                  timeStyle: 'short',
                })}  ${datasetName(item.dataset)}，${item.limit} 题，${STATUS_LABELS[item.status]}`,
              }))}
            />
            <Popconfirm
              title={active.status === 'running' ? '评测还在运行，停止并删除？' : '删除这条评测记录？'}
              description="删除后无法恢复。"
              okText="删除"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              onConfirm={() => deleteMutation.mutate(active.id)}
            >
              <Button type="text" icon={<DeleteOutlined />} aria-label="删除这条评测记录" />
            </Popconfirm>
          </div>

          {active.status === 'running' && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 16, maxWidth: 640 }}>
              <Progress
                percent={active.total ? Math.round((active.rows.length / active.total) * 100) : 0}
                format={() => `${active.rows.length} / ${active.total}`}
              />
              <Popconfirm title="停止这次评测？" onConfirm={() => cancelMutation.mutate(active.id)}>
                <Button loading={cancelMutation.isPending}>停止</Button>
              </Popconfirm>
            </div>
          )}

          {active.error && (
            <Alert type="error" title={`评测中断：${active.error}`} style={{ marginBottom: 14 }} />
          )}

          <section className="obs-section" style={{ marginTop: 20 }}>
            <div className="obs-sec-head">
              <h2 className="obs-sec-title">四种策略对比</h2>
              <Select<Metric>
                aria-label="对比的指标"
                value={metric}
                onChange={setFocusMetric}
                style={{ width: 130 }}
                options={METRICS.map((m) => ({
                  ...m,
                  disabled: m.value === 'accuracy' && !hasAccuracy,
                }))}
              />
            </div>
            <div style={{ maxWidth: 720, marginBottom: 26 }}>
              {TIERS.map((tier) => {
                const v = statOf(tier, metric)
                return (
                  <div key={tier} className="obs-metric-row">
                    <span>{modes[tier]}</span>
                    <div className="obs-bar-track" style={{ height: 10 }}>
                      <div
                        className="obs-bar-fill"
                        style={{ width: `${v == null ? 0 : Math.min(100, (v / metricMax) * 100)}%` }}
                      />
                    </div>
                    <span>{fmtMetric(metric, v)}</span>
                  </div>
                )
              })}
            </div>

            <div className="obs-table-wrap">
              <table className="obs-table">
                <caption>
                  模型 {active.model}，检索范围为
                  {active.paired ? `配套的 ${active.corpus_size ?? '—'} 份文档` : '全库'}。
                  {active.judge
                    ? `由 ${active.judge_model ?? '未记录的模型'} 判断对错，只评有答案的题，误拒算错。`
                    : '没有判断对错。'}
                  加粗为该项最好成绩。
                </caption>
                <thead>
                  <tr>
                    <th>策略</th>
                    <th>回答准确</th>
                    <th>
                      <Tooltip title="前 5 条结果里，目标文档命中率与证据词覆盖率两者取低">
                        召回@5
                      </Tooltip>
                    </th>
                    <th>文档命中</th>
                    <th>证据词覆盖</th>
                    <th>
                      <Tooltip title="第一条含有关键证据的结果排得越靠前，得分越高">MRR</Tooltip>
                    </th>
                    <th>拒答准确</th>
                    <th>误拒</th>
                    <th>
                      <Tooltip title="有准确率时：准确 45%、召回 25%、MRR 15%、拒答 15%；没有时：召回 45%、MRR 35%、拒答 20%">
                        综合分
                      </Tooltip>
                    </th>
                    <th>平均耗时</th>
                    <th>P95</th>
                    <th>Token</th>
                    <th>单次费用</th>
                    <th>出错</th>
                  </tr>
                </thead>
                <tbody>
                  {TIERS.map((tier) => {
                    const s = active.summary?.[tier]
                    return (
                      <tr key={tier}>
                        <td>{modes[tier]}</td>
                        <td className={bestMark(tier, 'accuracy')}>{fmtPct(s?.accuracy)}</td>
                        <td className={bestMark(tier, 'recall')}>{fmtPct(s?.recall)}</td>
                        <td className="quiet">{fmtPct(s?.doc_recall)}</td>
                        <td className="quiet">{fmtPct(s?.evidence)}</td>
                        <td className={bestMark(tier, 'mrr')}>{fmtScore(s?.mrr)}</td>
                        <td className={bestMark(tier, 'refusal')}>{fmtPct(s?.refusal)}</td>
                        <td>
                          {s?.false_refusals == null ? '—' : `${s.false_refusals}/${s.answerable}`}
                        </td>
                        <td>{tierScore(s)?.toFixed(1) ?? '—'}</td>
                        <td className={bestMark(tier, 'latency')}>{fmtSec(s?.latency)}</td>
                        <td className={bestMark(tier, 'p95')}>{fmtSec(s?.p95)}</td>
                        <td>{fmtNum(s?.tokens)}</td>
                        <td>{fmtCost(s?.cost)}</td>
                        <td>{(s?.errors ?? 0) + (s?.judge_errors ?? 0)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="obs-section">
            <div className="obs-sec-head">
              <h2 className="obs-sec-title">逐题结果</h2>
              <Segmented<'all' | 'issues'>
                value={caseFilter}
                onChange={setCaseFilter}
                options={[
                  { value: 'all', label: `全部 ${groupedRows.length}` },
                  { value: 'issues', label: `有问题 ${issueCases.length}` },
                ]}
              />
            </div>
            {visibleCases.length === 0 && (
              <div className="obs-empty">
                {active.status === 'running' ? '还没有结果。' : '没有发现问题。'}
              </div>
            )}
            {visibleCases.map((group) => (
              <div key={group.id} className="obs-case">
                <h3>{group.question}</h3>
                <div className="obs-case-grid">
                  {TIERS.map((tier) => {
                    const row = group.byMode[tier]
                    if (!row) {
                      return (
                        <div key={tier} className="obs-case-cell obs-sec-note">
                          {modes[tier]}：等待中
                        </div>
                      )
                    }
                    const status = caseStatus(row)
                    return (
                      <div key={tier} className="obs-case-cell">
                        <div className="obs-case-cell-head">
                          <strong style={{ fontWeight: 500 }}>{modes[tier]}</strong>
                          <span className={`obs-status ${status.tone}`}>{status.label}</span>
                        </div>
                        <div className="obs-source-meta">
                          {[
                            row.recall != null && `召回 ${fmtPct(row.recall)}`,
                            row.rr != null && `RR ${row.rr.toFixed(2)}`,
                            fmtSec(row.latency),
                            `${row.tokens} Token`,
                          ]
                            .filter(Boolean)
                            .join('，')}
                        </div>
                        {row.degraded?.length ? (
                          <div className="obs-source-meta" style={{ color: 'var(--obs-warn)' }}>
                            部分步骤失败：{row.degraded.join('、')}
                          </div>
                        ) : null}
                        <div className="obs-case-answer">{row.answer || '没有回答'}</div>
                        {row.reason && <div className="obs-source-meta">判断理由：{row.reason}</div>}
                        {row.sources.length > 0 && (
                          <div className="obs-source-meta" style={{ overflowWrap: 'anywhere' }}>
                            来源：{[...new Set(row.sources)].join('、')}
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
