import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Empty, Select, Skeleton, Space, Tag } from 'antd'
import {
  ApartmentOutlined,
  BookOutlined,
  CompressOutlined,
  MinusOutlined,
  PlusOutlined,
  ReloadOutlined,
} from '@ant-design/icons'
import { Pagination } from 'antd'
import type { FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import { api, useLibraries } from '@/api/workspace'

const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#06b6d4', '#ec4899']
const short = (s: string, max = 11) => (s.length > max ? s.slice(0, max - 1) + '…' : s)

export function GraphPage() {
  const { current } = useLibraries()
  const [params, setParams] = useSearchParams()
  const [relationFilter, setRelationFilter] = useState<string | null>(null)
  const [scale, setScale] = useState(1)

  const query = useQuery({
    queryKey: ['knowledge', 'graph-full'],
    queryFn: () =>
      api<{ nodes: [string, number][]; relations: [string, number][]; total: number }>(
        'knowledge/graph',
      ),
    staleTime: 0,
    refetchInterval: 30000,
  })
  const degree = useMemo(() => new Map(query.data?.nodes), [query.data])
  const nodes = [...degree.keys()]
  const relCounts = useMemo(() => query.data?.relations.slice(0, 6) ?? [], [query.data])
  const selected = params.get('topic') || nodes[0] || ''
  const [page, setPage] = useState(1)
  const selectNode = (name: string) => {
    setPage(1)
    setParams({ topic: name })
  }
  const area = useQuery({
    queryKey: ['knowledge', 'neighborhood', selected, relationFilter, page],
    enabled: !!selected,
    staleTime: 0,
    refetchInterval: 30000,
    queryFn: () =>
      api<{ items: FactRead[]; total: number }>(
        'knowledge/facts?' +
          new URLSearchParams({
            topic: selected,
            relation: relationFilter ?? '',
            page: String(page),
            edges_only: 'true',
          }),
      ),
  })
  const relColorMap = useMemo(() => {
    const map = new Map<string, string>()
    relCounts.forEach(([r], idx) => map.set(r, COLORS[idx % COLORS.length] ?? '#3b82f6'))
    return map
  }, [relCounts])

  const incident = useMemo(() => area.data?.items ?? [], [area.data])
  const radialItems = useMemo(() => {
    const seen = new Map<string, FactRead>()
    for (const f of incident) {
      const peer = f.subject === selected ? f.target : f.subject
      if (!seen.has(peer)) seen.set(peer, f)
    }
    return [...seen.entries()].slice(0, 20)
  }, [incident, selected])

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>知识图谱</h1>
          <span>{current?.name} · 同心辐射星型拓扑与实体邻域透视</span>
        </div>
        <Space>
          <Link to={selected ? `/knowledge?topic=${encodeURIComponent(selected)}` : '/knowledge'}>
            <Button icon={<BookOutlined />}>查看 Wiki 百科</Button>
          </Link>
          <Button
            icon={<ReloadOutlined />}
            onClick={() => {
              query.refetch()
              if (selected) area.refetch()
            }}
            loading={query.isFetching}
          >
            刷新
          </Button>
        </Space>
      </div>

      {/* Top 4 KPI Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '140px 140px 1fr 160px',
          gap: 12,
          marginBottom: 14,
        }}
      >
        <div className="obs-card" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>可见节点数</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: 'var(--obs-text-strong)' }}>
            {nodes.length}
          </div>
        </div>
        <div className="obs-card" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>关系边数</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: 'var(--obs-emerald)' }}>
            {query.data?.total ?? '—'}
          </div>
        </div>
        <div className="obs-card" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)', marginBottom: 6 }}>
            高频关系分布（点击图例筛选）
          </div>
          <Space size={6} wrap>
            {relCounts.map(([rel, count], idx) => {
              const color = COLORS[idx % COLORS.length]
              const active = relationFilter === rel
              return (
                <button
                  key={rel}
                  type="button"
                  onClick={() => {
                    setPage(1)
                    setRelationFilter(active ? null : rel)
                  }}
                  className="obs-pill"
                  style={{
                    cursor: 'pointer',
                    borderColor: active ? color : undefined,
                    background: active ? `${color}28` : undefined,
                  }}
                >
                  <i
                    style={{
                      width: 7,
                      height: 7,
                      borderRadius: '50%',
                      background: color,
                      display: 'inline-block',
                    }}
                  />
                  {rel} {count}
                </button>
              )
            })}
            {relationFilter && (
              <Button
                size="small"
                type="link"
                onClick={() => {
                  setPage(1)
                  setRelationFilter(null)
                }}
              >
                清除筛选
              </Button>
            )}
          </Space>
        </div>
        <div className="obs-card" style={{ padding: '12px 16px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>选中实体度数</div>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#60a5fa' }}>
            {degree.get(selected) ?? 0}
          </div>
        </div>
      </div>

      {query.isLoading ? (
        <Skeleton active paragraph={{ rows: 8 }} />
      ) : query.isError ? (
        <Alert type="error" title="知识图谱加载失败" />
      ) : !nodes.length ? (
        <div className="obs-card">
          <Empty description="当前知识库暂无图谱实体，请先导入文档" />
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 330px', gap: 14 }}>
          <div className="obs-graph-canvas" style={{ height: 'calc(100vh - 285px)', minHeight: 460 }}>
            <div
              style={{
                position: 'absolute',
                top: 12,
                left: 12,
                zIndex: 5,
                display: 'flex',
                gap: 8,
                alignItems: 'center',
              }}
            >
              <Select
                showSearch
                size="small"
                value={selected}
                onChange={selectNode}
                style={{ width: 220 }}
                options={nodes.map((n) => ({ value: n, label: `${n} (${degree.get(n)})` }))}
              />
              <span className="obs-pill">
                <ApartmentOutlined /> 同心辐射
              </span>
              <Button size="small" icon={<CompressOutlined />} onClick={() => setScale(1)}>
                适配全图
              </Button>
            </div>

            <div
              style={{
                position: 'absolute',
                bottom: 12,
                right: 12,
                zIndex: 5,
                display: 'flex',
                gap: 6,
              }}
            >
              <Button
                size="small"
                icon={<MinusOutlined />}
                onClick={() => setScale((s) => Math.max(0.6, s - 0.15))}
              />
              <Button
                size="small"
                icon={<PlusOutlined />}
                onClick={() => setScale((s) => Math.min(1.6, s + 0.15))}
              />
            </div>

            <svg
              viewBox="0 0 860 540"
              style={{
                width: '100%',
                height: '100%',
                transform: `scale(${scale})`,
                transformOrigin: 'center center',
                transition: 'transform 0.15s ease',
              }}
            >
              <circle
                cx="430"
                cy="270"
                r="145"
                fill="none"
                stroke="var(--obs-border)"
                strokeDasharray="4 6"
              />
              <circle
                cx="430"
                cy="270"
                r="230"
                fill="none"
                stroke="var(--obs-border)"
                strokeDasharray="4 6"
              />

              {radialItems.map(([peer, fact], idx) => {
                const inner = idx < 8
                const ringCount = inner ? Math.min(8, radialItems.length) : radialItems.length - 8
                const ringIdx = inner ? idx : idx - 8
                const radius = inner ? 145 : 230
                const angle =
                  (ringIdx / Math.max(1, ringCount)) * Math.PI * 2 - Math.PI / 2 + (inner ? 0 : 0.25)
                const x = 430 + Math.cos(angle) * radius
                const y = 270 + Math.sin(angle) * radius
                const color = relColorMap.get(fact.relation) ?? COLORS[idx % COLORS.length]
                return (
                  <g key={peer}>
                    <line
                      x1="430"
                      y1="270"
                      x2={x}
                      y2={y}
                      stroke={color}
                      strokeOpacity="0.55"
                      strokeWidth="1.5"
                      strokeDasharray="4 3"
                    />
                    <text
                      x={(430 + x) / 2}
                      y={(270 + y) / 2 - 4}
                      textAnchor="middle"
                      fill="var(--obs-muted)"
                      fontSize="10.5"
                    >
                      {short(fact.relation, 8)}
                    </text>
                    <g
                      role="button"
                      tabIndex={0}
                      style={{ cursor: 'pointer' }}
                      onClick={() => selectNode(peer)}
                    >
                      <title>{peer}</title>
                      <circle
                        cx={x}
                        cy={y}
                        r={inner ? 18 : 14}
                        fill={color}
                        fillOpacity="0.2"
                        stroke={color}
                        strokeWidth="2"
                      />
                      <text
                        x={x}
                        y={y + (inner ? 32 : 28)}
                        textAnchor="middle"
                        fill="var(--obs-text)"
                        fontSize="11.5"
                        fontWeight="500"
                      >
                        {short(peer)}
                      </text>
                    </g>
                  </g>
                )
              })}

              <g>
                <title>{selected}</title>
                <circle
                  cx="430"
                  cy="270"
                  r="30"
                  fill="#2563eb"
                  fillOpacity="0.28"
                  stroke="#60a5fa"
                  strokeWidth="2.5"
                />
                <circle cx="430" cy="270" r="18" fill="#3b82f6" />
                <text
                  x="430"
                  y="318"
                  textAnchor="middle"
                  fill="var(--obs-text-strong)"
                  fontSize="13"
                  fontWeight="700"
                >
                  {short(selected, 16)}
                </text>
              </g>
            </svg>
          </div>

          {/* Right Entity Inspector */}
          <aside
            className="obs-card"
            style={{
              height: 'calc(100vh - 285px)',
              minHeight: 460,
              display: 'flex',
              flexDirection: 'column',
            }}
          >
            <div
              style={{
                marginBottom: 12,
                paddingBottom: 10,
                borderBottom: '1px solid var(--obs-border)',
              }}
            >
              <div style={{ fontSize: 11.5, color: 'var(--obs-muted)' }}>实体属性 · 1 跳邻域</div>
              <h3 style={{ margin: '4px 0 6px', color: 'var(--obs-text-strong)' }}>{selected}</h3>
              <Space size={6} wrap>
                <Tag color="blue">关联关系 {area.data?.total ?? 0}</Tag>
                <Link to={`/knowledge?topic=${encodeURIComponent(selected)}`}>
                  <Tag color="green">打开 Wiki 词条 ›</Tag>
                </Link>
              </Space>
            </div>

            <div style={{ fontSize: 12, color: 'var(--obs-muted)', marginBottom: 8 }}>
              本页展示 {incident.length} 条关联，画布预览 {radialItems.length} 个邻居
            </div>
            <div style={{ overflowY: 'auto', flex: 1 }}>
              {area.isLoading && <Skeleton active />}
              {area.isError && <Alert type="error" title="邻域加载失败" />}
              {(area.data?.total ?? 0) > 100 && (
                <Pagination
                  simple
                  pageSize={100}
                  current={page}
                  total={area.data?.total}
                  onChange={setPage}
                  showSizeChanger={false}
                />
              )}
              {incident.map((f) => {
                const forward = f.subject === selected
                const peer = forward ? f.target : f.subject
                return (
                  <div
                    key={f.id}
                    style={{
                      padding: '8px 10px',
                      marginBottom: 8,
                      borderRadius: 8,
                      background: 'var(--obs-surface-2)',
                      border: '1px solid var(--obs-border)',
                      fontSize: 12,
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        gap: 6,
                        alignItems: 'center',
                      }}
                    >
                      <Tag color={forward ? 'cyan' : 'purple'} style={{ margin: 0 }}>
                        {forward ? f.relation : `← ${f.relation}`}
                      </Tag>
                      <button
                        type="button"
                        onClick={() => selectNode(peer)}
                        style={{
                          background: 'none',
                          border: 'none',
                          color: '#60a5fa',
                          cursor: 'pointer',
                          fontWeight: 600,
                          textAlign: 'right',
                        }}
                      >
                        {peer}
                      </button>
                    </div>
                    <div style={{ color: 'var(--obs-muted)', marginTop: 4, lineHeight: 1.45 }}>
                      {f.summary}
                    </div>
                    <div
                      style={{
                        marginTop: 4,
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                      }}
                    >
                      <span style={{ fontSize: 11, color: 'var(--obs-muted)' }}>{f.name}</span>
                      <EvidenceButton documentId={f.document_id} chunkId={f.chunk_id} />
                    </div>
                  </div>
                )
              })}
            </div>
          </aside>
        </div>
      )}
    </div>
  )
}
