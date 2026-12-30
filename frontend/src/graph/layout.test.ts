import { expect, it } from 'vitest'
import { layoutGraph, nodeLabel, type GraphNode } from './layout'

const frame = { width: 1280, height: 820, right: 380, corner: { width: 300, height: 260 } }
const nodes: GraphNode[] = [
  { id: '中心系统', degree: 20, hop: 0 },
  ...Array.from({ length: 20 }, (_, i) => ({ id: `直接相关的实体${i}`, degree: 2, hop: 1 })),
  ...Array.from({ length: 14 }, (_, i) => ({ id: `二跳实体${i}`, degree: 1, hop: 2 })),
]
const links = [
  ...Array.from({ length: 20 }, (_, i) => ({ source: '中心系统', target: `直接相关的实体${i}` })),
  ...Array.from({ length: 14 }, (_, i) => ({ source: `直接相关的实体${i}`, target: `二跳实体${i}` })),
]

it('节点都在画布里，且不被右侧面板盖住', () => {
  const pos = layoutGraph(nodes, links, '中心系统', frame)
  expect(Object.keys(pos)).toHaveLength(nodes.length)
  for (const p of Object.values(pos)) {
    expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true)
    expect(p.x).toBeGreaterThan(0)
    expect(p.x).toBeLessThan(frame.width - frame.right)
    expect(p.y).toBeLessThan(frame.height)
    expect(p.x < frame.corner.width && p.y < frame.corner.height).toBe(false)
  }
})

it('同样的数据每次位置相同，文字基本不重叠', () => {
  const pos = layoutGraph(nodes, links, '中心系统', frame)
  expect(layoutGraph(nodes, links, '中心系统', frame)).toEqual(pos)
  const points = Object.values(pos)
  let close = 0
  points.forEach((a, i) =>
    points.slice(i + 1).forEach((b) => {
      if (Math.abs(a.x - b.x) < 60 && Math.abs(a.y - b.y) < 16) close++
    }),
  )
  expect(close).toBeLessThanOrEqual(1)
})

it('没有数据时返回空，过长的名字截短', () => {
  expect(layoutGraph([], [], '', frame)).toEqual({})
  expect(nodeLabel('负有安全生产监督管理职责的部门')).toHaveLength(12)
})
