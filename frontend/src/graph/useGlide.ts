import { useCallback, useEffect, useRef, useState } from 'react'
import type { Point } from './layout'

const DURATION = 640

/**
 * 节点从旧位置滑到新位置，新出现的节点从 origin 长出来。
 * 返回当前位置，以及直接放置某个节点的方法（拖动结束时用，不再滑动）。
 */
export function useGlide(
  target: Record<string, Point>,
  origin: string,
): [Record<string, Point>, (id: string, point: Point) => void] {
  const [shown, setShown] = useState<Record<string, Point>>({})
  const live = useRef(shown)

  useEffect(() => {
    const from = live.current
    const still =
      Object.keys(from).length === 0 ||
      document.hidden ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (still) {
      const timer = setTimeout(() => {
        live.current = target
        setShown(target)
      }, 0)
      return () => clearTimeout(timer)
    }
    const start = performance.now()
    let frame = requestAnimationFrame(function tick(now) {
      const t = Math.min(1, Math.max(0, (now - start) / DURATION))
      const eased = 1 - (1 - t) ** 3
      const next: Record<string, Point> = {}
      for (const [id, to] of Object.entries(target)) {
        const a = from[id] ?? from[origin] ?? to
        next[id] = { x: a.x + (to.x - a.x) * eased, y: a.y + (to.y - a.y) * eased }
      }
      live.current = next
      setShown(next)
      if (t < 1) frame = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(frame)
  }, [target, origin])

  const place = useCallback((id: string, point: Point) => {
    live.current = { ...live.current, [id]: point }
    setShown(live.current)
  }, [])

  return [shown, place]
}
