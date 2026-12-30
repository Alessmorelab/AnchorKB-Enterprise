import { useEffect, useMemo, useRef, useState } from 'react'
import { MinusOutlined, PlusOutlined } from '@ant-design/icons'
import { SeaChart, type Camera, type SeaChartHandle } from '@/chart/SeaChart'
import type { Sounding } from '@/chart/soundings'
import { layoutGraph, nodeLabel, nodeRadius, type GraphNode, type Point } from './layout'
import { useGlide } from './useGlide'

export interface GraphEdge {
  source: string
  target: string
  relation: string
}

export interface GraphData {
  center: string
  nodes: GraphNode[]
  edges: GraphEdge[]
  /** 找到的路径，按顺序经过的实体 */
  course: string[]
}

const HOME: Camera = { x: 0, y: 0, k: 1 }
const MIN_ZOOM = 0.5
const MAX_ZOOM = 3
/** 右侧面板和左上角控件占去的地方，不放节点。窄屏时它们排在图的上下，不占位置 */
const PANEL = 392
const CORNER = { width: 306, height: 300 }

/** 实体浮在等深线上：中心是岛，关系越多的实体周围越浅。路径画成一条虚线航线。 */
export function GraphChart({
  data,
  onSelect,
}: {
  data: GraphData
  onSelect: (id: string) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<SeaChartHandle>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [camera, setCamera] = useState(HOME)
  const [hover, setHover] = useState<string | null>(null)
  const [held, setHeld] = useState<{ id: string; at: Point } | null>(null)
  const [moved, setMoved] = useState<{ center: string; at: Record<string, Point> }>({
    center: '',
    at: {},
  })
  const press = useRef<{ x: number; y: number; id?: string; from: Point; far: boolean } | null>(null)

  useEffect(() => {
    const el = box.current
    if (!el) return
    const sizes = new ResizeObserver(() =>
      setSize({ width: el.clientWidth, height: el.clientHeight }),
    )
    sizes.observe(el)
    // React 的滚轮事件是被动的，不能阻止页面跟着滚
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const px = e.clientX - rect.left
      const py = e.clientY - rect.top
      setCamera((c) => zoomAt(c, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)), px, py))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => {
      sizes.disconnect()
      el.removeEventListener('wheel', onWheel)
    }
  }, [])

  const { width, height } = size
  const right = width > 1000 ? PANEL : 0
  const base = useMemo(
    () =>
      width
        ? layoutGraph(data.nodes, data.edges, data.center, {
            width,
            height,
            right,
            corner: right ? CORNER : undefined,
          })
        : {},
    [data, width, height, right],
  )
  const settled = useMemo(
    () => (moved.center === data.center ? { ...base, ...moved.at } : base),
    [base, moved, data.center],
  )
  const [shown, place] = useGlide(settled, data.center)
  const at = (id: string) => (held?.id === id ? held.at : shown[id])

  const soundings = useMemo<Sounding[]>(
    () =>
      data.nodes.flatMap((n) => {
        const p = settled[n.id]
        if (!p || n.value) return []
        const middle = n.id === data.center
        return {
          x: p.x / width,
          y: p.y / height,
          weight: middle ? 0.96 : Math.min(0.46, 0.13 + n.degree * 0.018),
          spread: middle ? 0.072 : 0.052,
        }
      }),
    [data, settled, width, height],
  )

  const course = useMemo(() => new Set(data.course), [data.course])
  const legs = useMemo(() => {
    const pairs = new Set<string>()
    data.course.forEach((id, i) => {
      const next = data.course[i + 1]
      if (next) pairs.add(`${id}\n${next}`).add(`${next}\n${id}`)
    })
    return pairs
  }, [data.course])
  const near = useMemo(() => {
    if (!hover) return null
    const ids = new Set([hover])
    for (const e of data.edges) {
      if (e.source === hover) ids.add(e.target)
      if (e.target === hover) ids.add(e.source)
    }
    return ids
  }, [hover, data.edges])

  const zoomBy = (factor: number) =>
    setCamera((c) => zoomAt(c, factor, (width - right) / 2, height / 2))

  const select = (id: string) => {
    const p = at(id)
    if (p) {
      chart.current?.ripple(
        (p.x * camera.k + camera.x) / width,
        (p.y * camera.k + camera.y) / height,
      )
    }
    setHover(null)
    setCamera(HOME)
    onSelect(id)
  }

  return (
    <div
      ref={box}
      className={`obs-graph-chart ${held ? 'dragging' : ''}`}
      onPointerDown={(e) => {
        if (e.button !== 0 || (e.target as Element).closest('button')) return
        const id = (e.target as Element).closest<SVGGElement>('[data-node]')?.dataset.node
        press.current = {
          x: e.clientX,
          y: e.clientY,
          id,
          from: id ? { ...at(id)! } : { x: camera.x, y: camera.y },
          far: false,
        }
        e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={(e) => {
        const p = press.current
        if (!p) return
        const dx = e.clientX - p.x
        const dy = e.clientY - p.y
        if (Math.hypot(dx, dy) > 4) p.far = true
        if (!p.far) return
        if (p.id) {
          setHeld({
            id: p.id,
            at: { x: p.from.x + dx / camera.k, y: p.from.y + dy / camera.k },
          })
        } else setCamera((c) => ({ ...c, x: p.from.x + dx, y: p.from.y + dy }))
      }}
      onPointerUp={() => {
        const p = press.current
        press.current = null
        if (held) {
          place(held.id, held.at)
          setMoved((m) => ({
            center: data.center,
            at: { ...(m.center === data.center && m.at), [held.id]: held.at },
          }))
          setHeld(null)
        } else if (p?.id && !p.far) select(p.id)
      }}
      onPointerCancel={() => {
        press.current = null
        setHeld(null)
      }}
    >
      <SeaChart ref={chart} points={soundings} camera={camera} className="obs-graph-sea" />
      <svg width={width} height={height} role="group" aria-label="知识图谱">
        <g transform={`translate(${camera.x} ${camera.y}) scale(${camera.k})`}>
          {data.edges.map((e, i) => {
            const a = at(e.source)
            const b = at(e.target)
            if (!a || !b) return null
            const leg = legs.has(`${e.source}\n${e.target}`)
            const lit = hover === e.source || hover === e.target
            return (
              <g key={`${e.source}\n${e.relation}\n${e.target}\n${i}`}>
                <line
                  x1={a.x}
                  y1={a.y}
                  x2={b.x}
                  y2={b.y}
                  className={leg ? 'leg' : lit ? 'lit' : near ? 'dim' : ''}
                />
                {(leg || lit) && (
                  <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 + 4} className="relation">
                    {nodeLabel(e.relation, 10)}
                  </text>
                )}
              </g>
            )
          })}
          {data.nodes.map((n) => {
            const p = at(n.id)
            if (!p) return null
            const middle = n.id === data.center
            const r = nodeRadius(n)
            const tone = [
              middle && 'middle',
              n.value && 'value',
              course.has(n.id) && 'course',
              near && !near.has(n.id) && !course.has(n.id) && 'dim',
            ]
              .filter(Boolean)
              .join(' ')
            return (
              <g
                key={n.id}
                data-node={n.id}
                className={`node ${tone}`}
                transform={`translate(${p.x} ${p.y})`}
                role="button"
                tabIndex={0}
                aria-label={`${n.id}，${n.degree} 条关系`}
                onPointerEnter={() => !press.current && setHover(n.id)}
                onPointerLeave={() => setHover(null)}
                onKeyDown={(e) => e.key === 'Enter' && select(n.id)}
              >
                <title>{n.id}</title>
                <circle r={Math.max(18, r + 6)} className="hit" />
                {!n.value && <circle r={r} />}
                <text y={n.value ? 4 : r + 16}>{nodeLabel(n.id, middle ? 16 : undefined)}</text>
              </g>
            )
          })}
        </g>
      </svg>
      <div className="obs-graph-zoom">
        <button type="button" aria-label="放大" onClick={() => zoomBy(1.3)}>
          <PlusOutlined />
        </button>
        <button type="button" aria-label="缩小" onClick={() => zoomBy(1 / 1.3)}>
          <MinusOutlined />
        </button>
        <button
          type="button"
          onClick={() => {
            setCamera(HOME)
            setMoved({ center: '', at: {} })
          }}
        >
          复位
        </button>
      </div>
    </div>
  )
}

/** 以指针所在的点为中心缩放。 */
function zoomAt(c: Camera, factor: number, px: number, py: number): Camera {
  const k = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, c.k * factor))
  const ratio = k / c.k
  return { k, x: px - (px - c.x) * ratio, y: py - (py - c.y) * ratio }
}
