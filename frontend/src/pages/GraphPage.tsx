import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Empty, Pagination, Segmented, Select, Skeleton, Space, Tag, Tooltip } from 'antd'
import {
  ApartmentOutlined,
  BookOutlined,
  ClusterOutlined,
  CompressOutlined,
  MinusOutlined,
  NodeIndexOutlined,
  PlusOutlined,
  ReloadOutlined,
} from '@ant-design/icons'
import type { FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import { api, useLibraries } from '@/api/workspace'

const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#06b6d4', '#ec4899', '#ef4444', '#14b8a6']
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
  return pos
}

export function GraphPage() {
  const { current } = useLibraries()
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

  const relColorMap = useMemo(() => {
    const map = new Map<string, string>()
    relCounts.forEach(([r], idx) => map.set(r, COLORS[idx % COLORS.length] ?? '#3b82f6'))
    return map
  }, [relCounts])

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
            {current?.name} · 交互式力导向/辐射双模拓扑 · 支持滚轮缩放、节点拖拽、社区聚类与最短路径追踪
          </span>
        </div>
        <Space>
          <Link to={selected ? `/knowledge?topic=${encodeURIComponent(selected)}` : '/knowledge'}>
            <Button icon={<BookOutlined />}>查看 Wiki 百科</Button>
          </Link>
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

      {/* Top KPI + Relations */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '128px 128px 128px 1fr 140px',
          gap: 12,
          marginBottom: 12,
        }}
      >
        <div className="obs-card" style={{ padding: '12px 14px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>可见实体</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--obs-text-strong)' }}>
            {nodes.length.toLocaleString()}
          </div>
        </div>
        <div className="obs-card" style={{ padding: '12px 14px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>关系边数</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--obs-emerald)' }}>
            {(query.data?.total ?? 0).toLocaleString()}
          </div>
        </div>
        <div className="obs-card" style={{ padding: '12px 14px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>知识社区</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#a855f7' }}>{communities.length}</div>
        </div>
        <div className="obs-card" style={{ padding: '10px 14px' }}>
          <div style={{ fontSize: 11.5, color: 'var(--obs-muted)', marginBottom: 5 }}>
            高频关系筛选（点击切换）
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
                  {short(rel, 8)} {count}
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
                清除
              </Button>
            )}
          </Space>
        </div>
        <div className="obs-card" style={{ padding: '12px 14px' }}>
          <div style={{ fontSize: 12, color: 'var(--obs-muted)' }}>当前实体度数</div>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#60a5fa' }}>
            {degree.get(selected) ?? 0}
          </div>
        </div>
      </div>

      {/* Community Clustering Strip */}
      {communities.length > 0 && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            overflowX: 'auto',
            marginBottom: 12,
            paddingBottom: 2,
          }}
        >
          <span style={{ fontSize: 12, color: 'var(--obs-muted)', whiteSpace: 'nowrap' }}>
            <ClusterOutlined /> GraphRAG 社区聚类：
          </span>
          {communities.map((c) => {
            const color = COLORS[c.id % COLORS.length]
            const active = selected === c.hub
            return (
              <Tooltip
                key={c.id}
                title={`核心文档：${c.documents.slice(0, 3).join('、')} · ${c.edge_count} 条边`}
              >
                <button
                  type="button"
                  onClick={() => selectNode(c.hub)}
                  className="obs-pill"
                  style={{
                    cursor: 'pointer',
                    whiteSpace: 'nowrap',
                    borderColor: active ? color : undefined,
                    background: active ? `${color}24` : undefined,
                  }}
                >
                  <i
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: '50%',
                      background: color,
                      display: 'inline-block',
                    }}
                  />
                  {short(c.hub, 10)} ({c.node_count})
                </button>
              </Tooltip>
            )
          })}
        </div>
      )}

      {/* Shortest Path Banner */}
      {pathTarget && pathQuery.data && (
        <div
          className="obs-card"
          style={{
            marginBottom: 12,
            padding: '10px 14px',
            borderColor: pathQuery.data.found ? 'rgba(245,158,11,0.55)' : undefined,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <Space wrap size={6}>
              <Tag color={pathQuery.data.found ? 'gold' : 'default'} icon={<NodeIndexOutlined />} style={{ margin: 0 }}>
                {pathQuery.data.found ? `最短路径 · ${pathQuery.data.hops} 跳` : '5 跳内无连通路径'}
              </Tag>
              {pathQuery.data.found &&
                pathQuery.data.steps.map((st, idx) => (
                  <span key={idx} style={{ fontSize: 12.5, color: 'var(--obs-text)' }}>
                    <strong>{st.from}</strong>
                    <span style={{ color: '#fbbf24', margin: '0 4px' }}>—{st.relation}→</span>
                    {idx === pathQuery.data!.steps.length - 1 && <strong>{st.to}</strong>}
                  </span>
                ))}
            </Space>
            <Button size="small" type="link" onClick={() => setPathTarget(null)}>
              关闭路径
            </Button>
          </div>
        </div>
      )}

      {query.isLoading ? (
        <Skeleton active paragraph={{ rows: 8 }} />
      ) : query.isError ? (
        <Alert type="error" title="知识图谱加载失败" />
      ) : !nodes.length ? (
        <div className="obs-card">
          <Empty description="当前知识库暂无图谱实体，请先导入文档" />
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 340px', gap: 14 }}>
          <div
            className="obs-graph-canvas"
            style={{ height: 'calc(100vh - 335px)', minHeight: 460, cursor: 'grab', userSelect: 'none' }}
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
            {/* Top Controls */}
            <div
              style={{
                position: 'absolute',
                top: 12,
                left: 12,
                right: 12,
                zIndex: 5,
                display: 'flex',
                gap: 8,
                alignItems: 'center',
                flexWrap: 'wrap',
              }}
            >
              <Select
                showSearch
                size="small"
                value={selected}
                onChange={selectNode}
                style={{ width: 200 }}
                placeholder="中心实体"
                options={nodes.slice(0, 300).map((n) => ({ value: n, label: `${n} (${degree.get(n)})` }))}
              />
              <Select
                showSearch
                allowClear
                size="small"
                value={pathTarget}
                onChange={(v) => setPathTarget(v ?? null)}
                style={{ width: 190 }}
                placeholder="路径追踪到目标实体…"
                options={nodes
                  .slice(0, 300)
                  .filter((n) => n !== selected)
                  .map((n) => ({ value: n, label: n }))}
              />
              <Segmented
                size="small"
                value={layoutMode}
                onChange={(v) => {
                  setDragOverrides({})
                  setLayoutMode(v as 'force' | 'radial')
                }}
                options={[
                  { value: 'force', label: '力导向' },
                  { value: 'radial', label: '同心辐射' },
                ]}
              />
              <Button size="small" icon={<CompressOutlined />} onClick={resetView}>
                适配全图
              </Button>
              <span className="obs-pill" style={{ marginLeft: 'auto', fontSize: 11.5 }}>
                <ApartmentOutlined /> 子图 {subNodes.length} 点 · {subEdges.length} 边 · {Math.round(zoom * 100)}%
              </span>
            </div>

            {/* Zoom Buttons */}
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
                onClick={() => setZoom((z) => Math.max(0.45, Number((z - 0.15).toFixed(2))))}
              />
              <Button
                size="small"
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
                  const stroke = onPath
                    ? '#fbbf24'
                    : relColorMap.get(e.relation) ?? 'rgba(148,163,184,0.45)'
                  const mx = (p1.x + p2.x) / 2
                  const my = (p1.y + p2.y) / 2
                  return (
                    <g key={`${e.source}-${e.relation}-${e.target}-${idx}`}>
                      <line
                        x1={p1.x}
                        y1={p1.y}
                        x2={p2.x}
                        y2={p2.y}
                        stroke={stroke}
                        strokeWidth={onPath ? 3.2 : isHoverRelated ? 2.2 : 1.2}
                        opacity={onPath ? 1 : hoveredNode && !isHoverRelated ? 0.16 : 0.62}
                      />
                      {(onPath || isHoverRelated || (e.source === selected && subEdges.length <= 24)) && (
                        <text
                          x={mx}
                          y={my - 4}
                          textAnchor="middle"
                          fontSize="9.5"
                          fill={onPath ? '#fde68a' : 'var(--obs-muted)'}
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
                  const color = isCenter
                    ? '#2563eb'
                    : onPath
                      ? '#f59e0b'
                      : COLORS[n.community % COLORS.length] ?? '#10b981'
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
                      <title>{`${n.id}（度数 ${n.degree} · 社区 #${n.community + 1}，拖拽可移动，点击设为中心）`}</title>
                      {(isCenter || onPath) && (
                        <circle cx={p.x} cy={p.y} r={r + 5} fill={color} opacity="0.22" />
                      )}
                      <circle
                        cx={p.x}
                        cy={p.y}
                        r={r}
                        fill={color}
                        stroke={isCenter || onPath ? '#fef08a' : 'rgba(255,255,255,0.65)'}
                        strokeWidth={isCenter || onPath ? 2.4 : 1.2}
                      />
                      <rect
                        x={p.x - label.length * 4.5 - 6}
                        y={p.y + r + 3}
                        width={label.length * 9 + 12}
                        height={16}
                        rx={8}
                        fill="var(--obs-surface)"
                        stroke={onPath ? '#f59e0b' : 'var(--obs-border)'}
                        strokeWidth="0.8"
                        opacity="0.92"
                      />
                      <text
                        x={p.x}
                        y={p.y + r + 14}
                        textAnchor="middle"
                        fontSize="10"
                        fontWeight={isCenter || onPath ? 700 : 500}
                        fill={isCenter || onPath ? 'var(--obs-text-strong)' : 'var(--obs-text)'}
                      >
                        {label}
                      </text>
                    </g>
                  )
                })}
              </g>
            </svg>
          </div>

          {/* Right Entity Inspector */}
          <aside className="obs-card" style={{ height: 'calc(100vh - 335px)', minHeight: 460, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
            <div className="obs-sec-head" style={{ marginBottom: 10 }}>
              <span className="obs-sec-title" style={{ wordBreak: 'break-all' }}>
                {selected}
              </span>
              <Tag color="blue" style={{ margin: 0 }}>
                {area.data?.total ?? 0} 条关系
              </Tag>
            </div>
            <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
              {area.isLoading ? (
                <Skeleton active paragraph={{ rows: 5 }} />
              ) : incident.length === 0 ? (
                <Empty description="暂无匹配关系" />
              ) : (
                incident.map((f) => {
                  const other = f.subject === selected ? f.target : f.subject
                  const dir = f.subject === selected ? '→' : '←'
                  return (
                    <div
                      key={f.id}
                      style={{
                        background: 'var(--obs-surface-2)',
                        border: '1px solid var(--obs-border)',
                        borderRadius: 8,
                        padding: '8px 10px',
                        fontSize: 12,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 4 }}>
                        <Tag color="cyan" style={{ margin: 0, maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {dir} {f.relation}
                        </Tag>
                        <button
                          type="button"
                          onClick={() => selectNode(other)}
                          style={{
                            background: 'none',
                            border: 0,
                            padding: 0,
                            color: '#60a5fa',
                            fontWeight: 600,
                            cursor: 'pointer',
                            textAlign: 'left',
                          }}
                        >
                          {other}
                        </button>
                      </div>
                      {f.summary && (
                        <div style={{ color: 'var(--obs-muted)', lineHeight: 1.5, marginBottom: 6 }}>
                          {f.summary}
                        </div>
                      )}
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                        <span
                          style={{
                            fontSize: 11,
                            color: 'var(--obs-muted)',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                          title={f.name}
                        >
                          {f.name}
                        </span>
                        <EvidenceButton
                          documentId={f.document_id}
                          chunkId={f.chunk_id}
                        />
                      </div>
                    </div>
                  )
                })
              )}
            </div>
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
