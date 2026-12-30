/** 图谱布局：确定性的力导向松弛，同样的数据每次打开位置都一样。 */

export interface GraphNode {
  id: string
  degree: number
  /** 离中心几步 */
  hop: number
  /** 日期、金额这类取值，不是实体 */
  value?: boolean
}

export interface GraphLink {
  source: string
  target: string
}

export interface Point {
  x: number
  y: number
}

export interface Frame {
  width: number
  height: number
  /** 右侧浮动面板占去的宽度 */
  right: number
  /** 左上角控件占去的范围 */
  corner?: { width: number; height: number }
}

export const LABEL_MAX = 12
export const nodeLabel = (id: string, max = LABEL_MAX) =>
  id.length > max ? `${id.slice(0, max - 1)}…` : id

export function nodeRadius(node: GraphNode): number {
  if (node.hop === 0) return 13
  if (node.value) return 0
  return Math.min(9, 4 + Math.log2(node.degree + 1) * 1.2)
}

/** 中文约一字宽，西文约半字宽 */
function labelWidth(id: string): number {
  const label = nodeLabel(id)
  const wide = label.match(/[^\x20-\x7e]/g)?.length ?? 0
  return wide * 12.5 + (label.length - wide) * 7
}

export function layoutGraph(
  nodes: GraphNode[],
  links: GraphLink[],
  center: string,
  frame: Frame,
): Record<string, Point> {
  const pos: Record<string, Point> = {}
  if (nodes.length === 0) return pos
  const cx = Math.max(120, (frame.width - frame.right) / 2)
  const cy = frame.height / 2 + 14
  // 先按横竖比例排成椭圆，再松弛
  const stretch = Math.min(2, Math.max(0.8, cx / cy))
  const unit = Math.min(cy, cx) / 3.1

  const rings = [
    nodes.filter((n) => n.id !== center && n.hop <= 1),
    nodes.filter((n) => n.id !== center && n.hop > 1),
  ]
  pos[center] = { x: cx, y: cy }
  rings.forEach((ring, r) =>
    ring.forEach((n, i) => {
      const angle = (i / ring.length) * Math.PI * 2 - Math.PI / 2 + r * 0.4
      const reach = unit * (r === 0 ? 1.5 + (i % 2) * 0.35 : 2.5 + (i % 2) * 0.3)
      pos[n.id] = { x: cx + Math.cos(angle) * reach * stretch, y: cy + Math.sin(angle) * reach }
    }),
  )

  const ids = nodes.map((n) => n.id).filter((id) => pos[id])
  const speed: Record<string, Point> = Object.fromEntries(ids.map((id) => [id, { x: 0, y: 0 }]))
  const push = (id: string, x: number, y: number) => {
    if (id === center) return
    speed[id]!.x += x
    speed[id]!.y += y
  }
  const repel = unit * unit * 0.46
  for (let round = 0; round < 130; round++) {
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = pos[ids[i]!]!
        const b = pos[ids[j]!]!
        // 文字是横的，左右要比上下离得更远
        const dx = (b.x - a.x) / 1.5
        const dy = b.y - a.y
        const d2 = dx * dx + dy * dy + 40
        const force = repel / d2 / Math.sqrt(d2)
        push(ids[i]!, -dx * force, -dy * force)
        push(ids[j]!, dx * force, dy * force)
      }
    }
    for (const { source, target } of links) {
      const a = pos[source]
      const b = pos[target]
      if (!a || !b || source === target) continue
      const dx = b.x - a.x
      const dy = b.y - a.y
      const d = Math.max(1, Math.hypot(dx, dy))
      const rest = unit * (source === center || target === center ? 1.55 : 1.15)
      const pull = ((d - rest) / d) * 0.032
      push(source, dx * pull, dy * pull)
      push(target, -dx * pull, -dy * pull)
    }
    for (const id of ids) {
      if (id === center) continue
      const v = speed[id]!
      const p = pos[id]!
      v.x = (v.x + (cx - p.x) * 0.005) * 0.82
      v.y = (v.y + (cy - p.y) * 0.009) * 0.82
      p.x += Math.max(-20, Math.min(20, v.x))
      p.y += Math.max(-20, Math.min(20, v.y))
    }
    if (round > 90) separate(ids, center, pos)
    clamp(ids, pos, frame)
  }
  return pos
}

/** 把重叠的文字推开。 */
function separate(ids: string[], center: string, pos: Record<string, Point>) {
  for (let i = 0; i < ids.length; i++) {
    for (let j = i + 1; j < ids.length; j++) {
      const [idA, idB] = [ids[i]!, ids[j]!]
      const a = pos[idA]!
      const b = pos[idB]!
      const overX = (labelWidth(idA) + labelWidth(idB)) / 2 + 12 - Math.abs(b.x - a.x)
      const overY = 36 - Math.abs(b.y - a.y)
      if (overX <= 0 || overY <= 0) continue
      const axis = overX < overY ? 'x' : 'y'
      const move = (axis === 'x' ? overX : overY) * 0.5 * (b[axis] >= a[axis] ? 1 : -1)
      if (idA !== center) a[axis] -= idB === center ? move * 2 : move
      if (idB !== center) b[axis] += idA === center ? move * 2 : move
    }
  }
}

function clamp(
  ids: string[],
  pos: Record<string, Point>,
  { width, height, right, corner }: Frame,
) {
  for (const id of ids) {
    const p = pos[id]!
    const half = labelWidth(id) / 2 + 14
    p.x = Math.max(half, Math.min(width - right - half, p.x))
    p.y = Math.max(corner ? 96 : 40, Math.min(height - 62, p.y))
    if (corner && p.x - half < corner.width && p.y < corner.height) {
      // 从近的一侧离开
      if (corner.width - p.x + half < corner.height - p.y) p.x = corner.width + half
      else p.y = corner.height
    }
  }
}
