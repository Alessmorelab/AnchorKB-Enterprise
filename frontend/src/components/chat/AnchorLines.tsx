import { type RefObject, useEffect, useState } from 'react'
import { activeTarget, useAnchors } from '@/chat/anchors'

interface Line {
  key: string
  d: string
  end: [number, number]
}

const visibleIn = (box: DOMRect, area: DOMRect) =>
  box.bottom > area.top + 6 && box.top < area.bottom - 6

/** 从引用编号沿行底引出，越过正文右缘后弯向出处。文字不会被线压住。 */
function trace(root: HTMLElement, target: NonNullable<ReturnType<typeof activeTarget>>): Line[] {
  const origin = root.getBoundingClientRect()
  const reading = root.querySelector('[data-reading]')?.getBoundingClientRect()
  const margin = root.querySelector('[data-margin]')?.getBoundingClientRect()
  const message = root.querySelector<HTMLElement>(
    `[data-message="${CSS.escape(target.messageId)}"]`,
  )
  if (!reading || !margin || !message || margin.left < reading.right - 4) return []
  const edge = message.getBoundingClientRect().right + 10
  const scope = target.claim
    ? message.querySelector(`[data-claim="${CSS.escape(target.claim)}"]`)
    : message
  if (!scope) return []

  return target.ordinals.flatMap((n) => {
    const card = root.querySelector(`[data-source="${n}"]`)?.getBoundingClientRect()
    if (!card) return []
    const badge = Math.min(Math.max(card.top + 27, margin.top + 10), margin.bottom - 10)
    if (!visibleIn(card, margin)) return []
    return [...scope.querySelectorAll(`[data-cite="${n}"]`)].flatMap((pill, i) => {
      const from = pill.getBoundingClientRect()
      if (!visibleIn(from, reading)) return []
      const x1 = from.left + from.width / 2 - origin.left
      const y1 = from.bottom - origin.top + 1
      const base = y1 + 5
      const turn = edge - origin.left
      const x2 = card.left - origin.left
      const y2 = badge - origin.top
      const bend = (x2 - turn) * 0.55
      return {
        key: `${n}-${i}`,
        d: `M${x1} ${y1}q0 5 6 5H${turn}C${turn + bend} ${base} ${x2 - bend} ${y2} ${x2} ${y2}`,
        end: [x2, y2] as [number, number],
      }
    })
  })
}

/** 锚线：把一句回答连到右侧的出处。只在两者并排时绘制。 */
export function AnchorLines({ root }: { root: RefObject<HTMLElement | null> }) {
  const target = useAnchors(activeTarget)
  const [lines, setLines] = useState<Line[]>([])

  useEffect(() => {
    const el = root.current
    let frame = 0
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setLines(el && target ? trace(el, target) : []))
    }
    update()
    if (!el || !target) return () => cancelAnimationFrame(frame)
    // 正文和来源栏各自滚动；展开来源、打开历史栏都会改变位置
    el.addEventListener('scroll', update, true)
    const sizes = new ResizeObserver(update)
    el.querySelectorAll('[data-reading], [data-message], [data-source]').forEach((node) =>
      sizes.observe(node),
    )
    return () => {
      cancelAnimationFrame(frame)
      el.removeEventListener('scroll', update, true)
      sizes.disconnect()
    }
  }, [root, target])

  if (!target || lines.length === 0) return null
  return (
    <svg className="obs-anchor-lines" aria-hidden="true">
      {lines.map((line) => (
        <g key={line.key}>
          <path d={line.d} pathLength={1} />
          <circle cx={line.end[0]} cy={line.end[1]} r={4} />
        </g>
      ))}
    </svg>
  )
}
