import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Pagination, Segmented, Select, Skeleton, Space, Tooltip } from 'antd'
import { MinusOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import type { FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import { api } from '@/api/workspace'

const COMMUNITY_COLORS = 8
const communityColor = (id: number) =>
  id < COMMUNITY_COLORS ? `var(--obs-cat-${id + 1})` : 'var(--obs-border-strong)'
const short = (s: string, max = 10) => (s.length > max ? s.slice(0, max - 1) + '…' : s)

interface SubNode {
  id: string
  degree: number
  community: number
  hop: number
}
interface SubEdge {
  source: string
  target: string
  relation: string
  document_name: string
  chunk_id: string
}
interface CommunityItem {
  id: number
  hub: string
  title: string
  node_count: number
  edge_count: number
  top_entities: [string, number][]
  documents: string[]
  sample_edges: string[]
}
interface PathResp {
  found: boolean
  hops: number
  nodes: string[]
  steps: {
    from: string
    to: string
    subject: string
    relation: string
    target: string
    document_name: string
    chunk_id: string
  }[]
}

interface Pos {
  x: number
  y: number
}

const W = 900
const H = 560
const CX = W / 2
const CY = H / 2

function computeLayout(
  nodes: SubNode[],
  edges: SubEdge[],
  center: string,
  layoutMode: 'force' | 'radial',
): Record<string, Pos> {
  const pos: Record<string, Pos> = {}
  if (!nodes.length) return pos

  const hop1 = nodes.filter((n) => n.hop === 1)
  const hop2 = nodes.filter((n) => n.hop >= 2)

  // 初始位置：同心圆分布，既可作为 Radial 最终布局，也是 Force 的稳定初始态
  pos[center] = { x: CX, y: CY }
  hop1.forEach((n, i) => {
    const angle = (i / Math.max(1, hop1.length)) * Math.PI * 2 - Math.PI / 2
    const r = hop1.length > 14 ? (i % 2 === 0 ? 145 : 195) : 160
    pos[n.id] = { x: CX + Math.cos(angle) * r, y: CY + Math.sin(angle) * r }
  })
  hop2.forEach((n, i) => {
    const angle = (i / Math.max(1, hop2.length)) * Math.PI * 2 - Math.PI / 4
    const r = 248 + (i % 2) * 32
    pos[n.id] = { x: CX + Math.cos(angle) * r, y: CY + Math.sin(angle) * r }
  })
  for (const n of nodes) {
    if (!pos[n.id]) pos[n.id] = { x: CX, y: CY }
  }
  if (layoutMode === 'radial') return pos

  // 纯 TypeScript 确定性力导向松弛（库仑斥力 + 弹簧引力 + 中心引力 + 碰撞分离）
  const vel: Record<string, Pos> = {}
  for (const n of nodes) vel[n.id] = { x: 0, y: 0 }

  for (let iter = 0; iter < 110; iter++) {
    const damping = 0.82
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i]!.id
        const b = nodes[j]!.id
        const dx = pos[b]!.x - pos[a]!.x
        const dy = pos[b]!.y - pos[a]!.y
        const distSq = dx * dx + dy * dy + 25
        const dist = Math.sqrt(distSq)
        const force = 5400 / distSq
        const fx = (dx / dist) * force
        const fy = (dy / dist) * force
        if (a !== center) {
          vel[a]!.x -= fx
          vel[a]!.y -= fy
        }
        if (b !== center) {
          vel[b]!.x += fx
          vel[b]!.y += fy
        }
      }
    }

    for (const e of edges) {
      const pa = pos[e.source]
      const pb = pos[e.target]
      if (!pa || !pb || e.source === e.target) continue
      const dx = pb.x - pa.x
      const dy = pb.y - pa.y
      const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy))
      const ideal = e.source === center || e.target === center ? 148 : 112
      const spring = (dist - ideal) * 0.032
      const fx = (dx / dist) * spring
      const fy = (dy / dist) * spring
      if (e.source !== center) {
        vel[e.source]!.x += fx
        vel[e.source]!.y += fy
      }
      if (e.target !== center) {
        vel[e.target]!.x -= fx
        vel[e.target]!.y -= fy
      }
    }

    for (const n of nodes) {
      if (n.id === center) continue
      const p = pos[n.id]!
      const v = vel[n.id]!
      // 轻中心引力防止孤立节点飘走
      v.x = (v.x + (CX - p.x) * 0.008) * damping
      v.y = (v.y + (CY - p.y) * 0.008) * damping
      p.x = Math.max(66, Math.min(W - 66, p.x + Math.max(-18, Math.min(18, v.x))))
      p.y = Math.max(46, Math.min(H - 46, p.y + Math.max(-18, Math.min(18, v.y))))
    }
  }
  return fillCanvas(pos)
}

/** 节点少时布局会缩在中间一小块，按比例放大到占满画布。 */
function fillCanvas(pos: Record<string, Pos>): Record<string, Pos> {
  const points = Object.values(pos)
  const reachX = Math.max(1, ...points.map((p) => Math.abs(p.x - CX)))
  const reachY = Math.max(1, ...points.map((p) => Math.abs(p.y - CY)))
  const scale = Math.min(1.9, Math.max(1, Math.min((CX - 70) / reachX, (CY - 56) / reachY)))
  return Object.fromEntries(
    Object.entries(pos).map(([id, p]) => [
      id,
      { x: CX + (p.x - CX) * scale, y: CY + (p.y - CY) * scale },
    ]),
  )
}

export function GraphPage() {
  const [params, setParams] = useSearchParams()
  const [relationFilter, setRelationFilter] = useState<string | null>(null)
  const [layoutMode, setLayoutMode] = useState<'force' | 'radial'>('force')
  const [pathTarget, setPathTarget] = useState<string | null>(null)
  const [page, setPage] = useState(1)

  // 缩放与画布平移状态 + 节点拖拽覆盖坐标
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState<Pos>({ x: 0, y: 0 })
  const [dragOverrides, setDragOverrides] = useState<Record<string, Pos>>({})
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)
  const dragStateRef = useRef<{
    kind: 'pan' | 'node'
    nodeId?: string
    startX: number
    startY: number
    originX: number
    originY: number
    moved: boolean
  } | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)

  const query = useQuery({
    queryKey: ['knowledge', 'graph-full'],
    queryFn: () =>
      api<{ nodes: [string, number][]; relations: [string, number][]; total: number }>(
        'knowledge/graph',
      ),
    staleTime: 0,
    refetchInterval: 30000,
  })

  const communitiesQuery = useQuery({
    queryKey: ['knowledge', 'communities'],
    queryFn: () => api<{ items: CommunityItem[] }>('knowledge/communities?limit=8'),
    staleTime: 30000,
  })

  const degree = useMemo(() => new Map(query.data?.nodes), [query.data])
  const nodes = useMemo(() => [...degree.keys()], [degree])
  const relCounts = useMemo(() => query.data?.relations.slice(0, 6) ?? [], [query.data])
  const selected = params.get('topic') || nodes[0] || ''

  const selectNode = (name: string) => {
    setPage(1)
    setDragOverrides({})
    setParams({ topic: name })
  }

  const subgraphQuery = useQuery({
    queryKey: ['knowledge', 'subgraph', selected, relationFilter],
    enabled: !!selected,
    queryFn: () =>
      api<{ center: string; nodes: SubNode[]; edges: SubEdge[] }>(
        'knowledge/subgraph?' +
          new URLSearchParams({
            topic: selected,
            relation: relationFilter ?? '',
            max_nodes: '44',
          }),
      ),
  })

  const pathQuery = useQuery({
    queryKey: ['knowledge', 'path', selected, pathTarget],
    enabled: Boolean(selected && pathTarget && selected !== pathTarget),
    queryFn: () =>
      api<PathResp>(
        'knowledge/path?' +
          new URLSearchParams({
            source: selected,
            target: pathTarget!,
          }),
      ),
  })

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

  const subNodes = useMemo(() => subgraphQuery.data?.nodes ?? [], [subgraphQuery.data])
  const subEdges = useMemo(() => subgraphQuery.data?.edges ?? [], [subgraphQuery.data])

  const basePositions = useMemo(
    () => computeLayout(subNodes, subEdges, selected, layoutMode),
    [subNodes, subEdges, selected, layoutMode],
  )

  const positions = useMemo(() => {
    if (!Object.keys(dragOverrides).length) return basePositions
    return { ...basePositions, ...dragOverrides }
  }, [basePositions, dragOverrides])

  useEffect(() => {
    const onMove = (ev: MouseEvent) => {
      const ds = dragStateRef.current
      if (!ds) return
      const dx = ev.clientX - ds.startX
      const dy = ev.clientY - ds.startY
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) ds.moved = true
      if (ds.kind === 'pan') {
        setPan({ x: ds.originX + dx, y: ds.originY + dy })
      } else if (ds.kind === 'node' && ds.nodeId && svgRef.current) {
        const rect = svgRef.current.getBoundingClientRect()
        const scaleX = W / Math.max(1, rect.width) / zoom
        const scaleY = H / Math.max(1, rect.height) / zoom
        setDragOverrides((prev) => ({
          ...prev,
          [ds.nodeId!]: {
            x: ds.originX + dx * scaleX,
            y: ds.originY + dy * scaleY,
          },
        }))
      }
    }
    const onUp = () => {
      dragStateRef.current = null
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [zoom])

  const pathNodeSet = useMemo(
    () => new Set(pathQuery.data?.found ? pathQuery.data.nodes : []),
    [pathQuery.data],
  )
  const pathEdgeSet = useMemo(() => {
    const s = new Set<string>()
    if (pathQuery.data?.found) {
      for (const st of pathQuery.data.steps) {
        s.add(`${st.from}||${st.to}`)
        s.add(`${st.to}||${st.from}`)
      }
    }
    return s
  }, [pathQuery.data])

  const incident = useMemo(() => area.data?.items ?? [], [area.data])
  const communities = communitiesQuery.data?.items ?? []

  const resetView = () => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
    setDragOverrides({})
  }

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>知识图谱</h1>
          <span>
            从文档中提取的 {nodes.length.toLocaleString()} 个实体和{' '}
            {(query.data?.total ?? 0).toLocaleString()} 条关系。
          </span>
        </div>
        <Space>
          {selected && (
            <Link to={`/knowledge?topic=${encodeURIComponent(selected)}`}>
              <Button>查看词条</Button>
            </Link>
          )}
          <Button
            icon={<ReloadOutlined />}
            onClick={() => {
              query.refetch()
              communitiesQuery.refetch()
              if (selected) {
                subgraphQuery.refetch()
                area.refetch()
              }
            }}
            loading={query.isFetching}
          >
            刷新
          </Button>
        </Space>
      </div>

      {nodes.length > 0 && (
        <div className="obs-toolbar" style={{ marginTop: 0 }}>
          <Select
            showSearch
            aria-label="中心实体"
            value={selected}
            onChange={selectNode}
            style={{ width: 220 }}
            placeholder="中心实体"
            options={nodes
              .slice(0, 300)
              .map((n) => ({ value: n, label: `${n}（${degree.get(n)}）` }))}
          />
          <Select
            allowClear
            aria-label="按关系筛选"
            value={relationFilter}
            onChange={(v) => {
              setPage(1)
              setRelationFilter(v ?? null)
            }}
            style={{ width: 170 }}
            placeholder="全部关系"
            options={relCounts.map(([rel, count]) => ({ value: rel, label: `${rel}（${count}）` }))}
          />
          <Select
            showSearch
            allowClear
            aria-label="查找到另一实体的路径"
            value={pathTarget}
            onChange={(v) => setPathTarget(v ?? null)}
            style={{ width: 220 }}
            placeholder="查找到另一实体的路径"
            options={nodes
              .slice(0, 300)
              .filter((n) => n !== selected)
              .map((n) => ({ value: n, label: n }))}
          />
          <Segmented<'force' | 'radial'>
            value={layoutMode}
            onChange={(v) => {
              setDragOverrides({})
              setLayoutMode(v)
            }}
            options={[
              { value: 'force', label: '自由布局' },
              { value: 'radial', label: '环形布局' },
            ]}
          />
        </div>
      )}

      {communities.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 14 }}>
          {communities.map((c) => (
            <Tooltip
              key={c.id}
              title={`来自 ${c.documents.slice(0, 3).join('、')}，${c.edge_count} 条关系`}
            >
              <button
                type="button"
                onClick={() => selectNode(c.hub)}
                className={`obs-pill ${selected === c.hub ? 'active' : ''}`}
              >
                <i className="obs-swatch" style={{ background: communityColor(c.id) }} />
                {short(c.hub, 12)} {c.node_count}
              </button>
            </Tooltip>
          ))}
        </div>
      )}

      {pathTarget && pathQuery.data && (
        <p style={{ margin: '0 0 14px', lineHeight: 1.8 }}>
          {pathQuery.data.found ? (
            <>
              {pathQuery.data.hops} 步可达：
              {pathQuery.data.steps.map((st, idx) => (
                <span key={idx}>
                  <strong>{st.from}</strong>
                  <span className="obs-relation-name"> {st.relation} → </span>
                  {idx === pathQuery.data!.steps.length - 1 && <strong>{st.to}</strong>}
                </span>
              ))}
            </>
          ) : (
            `「${selected}」和「${pathTarget}」在 5 步内没有关联。`
          )}
        </p>
      )}

      {query.isLoading ? (
        <Skeleton active paragraph={{ rows: 8 }} />
      ) : query.isError ? (
        <Alert type="error" title="知识图谱加载失败" />
      ) : !nodes.length ? (
        <div className="obs-empty">
          这个知识库还没有提取出实体。上传内容较丰富的文档后，图谱会自动生成。
        </div>
      ) : (
        <div className="obs-graph-layout">
          <div
            className="obs-graph-canvas"
            style={{ height: 'calc(100vh - 250px)', minHeight: 460, cursor: 'grab', userSelect: 'none' }}
            onWheel={(e) => {
              e.preventDefault()
              const delta = e.deltaY < 0 ? 0.12 : -0.12
              setZoom((z) => Math.max(0.45, Math.min(2.6, Number((z + delta).toFixed(2)))))
            }}
            onMouseDown={(e) => {
              if ((e.target as HTMLElement).closest('button, .ant-select, .ant-segmented, g[data-node]')) {
                return
              }
              dragStateRef.current = {
                kind: 'pan',
                startX: e.clientX,
                startY: e.clientY,
                originX: pan.x,
                originY: pan.y,
                moved: false,
              }
            }}
          >
            <div className="obs-graph-hint">
              显示 {subNodes.length} 个实体、{subEdges.length} 条关系。滚轮缩放，拖动可移动。
            </div>
            <div className="obs-graph-zoom">
              <Button onClick={resetView}>复位</Button>
              <Button
                aria-label="缩小"
                icon={<MinusOutlined />}
                onClick={() => setZoom((z) => Math.max(0.45, Number((z - 0.15).toFixed(2))))}
              />
              <Button
                aria-label="放大"
                icon={<PlusOutlined />}
                onClick={() => setZoom((z) => Math.min(2.6, Number((z + 0.15).toFixed(2))))}
              />
            </div>

            <svg
              ref={svgRef}
              viewBox={`0 0 ${W} ${H}`}
              style={{ width: '100%', height: '100%' }}
            >
              <g
                transform={`translate(${pan.x + (W * (1 - zoom)) / 2}, ${pan.y + (H * (1 - zoom)) / 2}) scale(${zoom})`}
              >
                {layoutMode === 'radial' && (
                  <>
                    <circle cx={CX} cy={CY} r="160" fill="none" stroke="var(--obs-border)" strokeDasharray="4 6" />
                    <circle cx={CX} cy={CY} r="255" fill="none" stroke="var(--obs-border)" strokeDasharray="4 6" opacity="0.55" />
                  </>
                )}

                {/* Edges */}
                {subEdges.map((e, idx) => {
                  const p1 = positions[e.source]
                  const p2 = positions[e.target]
                  if (!p1 || !p2) return null
                  const onPath = pathEdgeSet.has(`${e.source}||${e.target}`)
                  const isHoverRelated =
                    hoveredNode != null && (e.source === hoveredNode || e.target === hoveredNode)
                  const mx = (p1.x + p2.x) / 2
                  const my = (p1.y + p2.y) / 2
                  return (
                    <g key={`${e.source}-${e.relation}-${e.target}-${idx}`}>
                      <line
                        x1={p1.x}
                        y1={p1.y}
                        x2={p2.x}
                        y2={p2.y}
                        className={`obs-graph-edge ${onPath || isHoverRelated ? 'on-path' : ''}`}
                        strokeWidth={onPath ? 2.5 : 1.2}
                        opacity={hoveredNode && !onPath && !isHoverRelated ? 0.25 : 1}
                      />
                      {(onPath || isHoverRelated || (e.source === selected && subEdges.length <= 24)) && (
                        <text
                          x={mx}
                          y={my - 4}
                          textAnchor="middle"
                          fontSize="10"
                          fill="var(--obs-muted)"
                          stroke="var(--obs-surface)"
                          strokeWidth={3}
                          paintOrder="stroke"
                          style={{ pointerEvents: 'none' }}
                        >
                          {short(e.relation, 7)}
                        </text>
                      )}
                    </g>
                  )
                })}

                {/* Nodes */}
                {subNodes.map((n) => {
                  const p = positions[n.id]
                  if (!p) return null
                  const isCenter = n.id === selected
                  const onPath = pathNodeSet.has(n.id)
                  const emphasized = isCenter || onPath
                  const color = communityColor(n.community)
                  const r = isCenter ? 22 : n.hop === 1 ? Math.min(15, 9 + Math.log2(n.degree + 1) * 1.8) : 8.5
                  const label = short(n.id, isCenter ? 12 : 9)
                  const dimmed =
                    hoveredNode != null &&
                    hoveredNode !== n.id &&
                    !subEdges.some(
                      (e) =>
                        (e.source === hoveredNode && e.target === n.id) ||
                        (e.target === hoveredNode && e.source === n.id),
                    )
                  return (
                    <g
                      key={n.id}
                      data-node={n.id}
                      style={{ cursor: 'pointer', opacity: dimmed && !onPath ? 0.25 : 1 }}
                      onMouseEnter={() => setHoveredNode(n.id)}
                      onMouseLeave={() => setHoveredNode(null)}
                      onMouseDown={(ev) => {
                        ev.stopPropagation()
                        dragStateRef.current = {
                          kind: 'node',
                          nodeId: n.id,
                          startX: ev.clientX,
                          startY: ev.clientY,
                          originX: p.x,
                          originY: p.y,
                          moved: false,
                        }
                      }}
                      onClick={(ev) => {
                        ev.stopPropagation()
                        if (dragStateRef.current?.moved) return
                        selectNode(n.id)
                      }}
                    >
                      <title>{`${n.id}，${n.degree} 条关系。点击设为中心`}</title>
                      <circle
                        cx={p.x}
                        cy={p.y}
                        r={r}
                        fill={color}
                        stroke={emphasized ? 'var(--obs-text-strong)' : 'var(--obs-surface)'}
                        strokeWidth={2}
                      />
                      <text
                        x={p.x}
                        y={p.y + r + 14}
                        textAnchor="middle"
                        fontSize={isCenter ? 13 : 11}
                        fontWeight={emphasized ? 600 : 400}
                        fill={emphasized ? 'var(--obs-text-strong)' : 'var(--obs-text)'}
                        stroke="var(--obs-surface)"
                        strokeWidth={3}
                        paintOrder="stroke"
                      >
                        {label}
                      </text>
                    </g>
                  )
                })}
              </g>
            </svg>
          </div>

          <aside style={{ maxHeight: 'calc(100vh - 250px)', minHeight: 0, overflowY: 'auto' }}>
            <h2 className="obs-sec-title" style={{ overflowWrap: 'anywhere' }}>
              {selected}
            </h2>
            <p className="obs-sec-note" style={{ margin: '2px 0 12px' }}>
              {area.data?.total ?? 0} 条关系
            </p>
            {area.isLoading ? (
              <Skeleton active paragraph={{ rows: 5 }} />
            ) : incident.length === 0 ? (
              <div className="obs-empty">没有符合条件的关系。</div>
            ) : (
              incident.map((f) => {
                const outgoing = f.subject === selected
                const other = outgoing ? f.target : f.subject
                return (
                  <div key={f.id} className="obs-relation">
                    <div>
                      <span className="obs-relation-name">
                        {outgoing ? `${f.relation} → ` : `← ${f.relation} `}
                      </span>
                      <button type="button" className="obs-link" onClick={() => selectNode(other)}>
                        {other}
                      </button>
                    </div>
                    {f.summary && <div style={{ fontSize: 13 }}>{f.summary}</div>}
                    <div className="obs-source-meta" style={{ display: 'flex', gap: 10 }}>
                      <span className="obs-row-title" style={{ fontSize: 12, color: 'inherit' }}>
                        {f.name}
                      </span>
                      <EvidenceButton documentId={f.document_id} chunkId={f.chunk_id} />
                    </div>
                  </div>
                )
              })
            )}
            {(area.data?.total ?? 0) > 100 && (
              <div style={{ paddingTop: 10, borderTop: '1px solid var(--obs-border)', textAlign: 'right' }}>
                <Pagination
                  size="small"
                  current={page}
                  pageSize={100}
                  total={area.data?.total ?? 0}
                  onChange={setPage}
                  showSizeChanger={false}
                />
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  )
}
