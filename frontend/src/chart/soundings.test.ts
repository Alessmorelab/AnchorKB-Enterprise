import { expect, it } from 'vitest'
import { calmDistance, daysSince, placeDocs, shortTitle } from './soundings'

const calm = { x: 0.5, y: 0.48, rx: 0.3, ry: 0.34 }

it('文档不会压住中间的提问框，每次打开位置不变', () => {
  const docs = Array.from({ length: 87 }, (_, i) => i)
  const placed = placeDocs(docs, calm)
  expect(placed.length).toBeGreaterThan(80)
  for (const p of placed) {
    expect(calmDistance(calm, p.x, p.y)).toBeGreaterThan(1)
    expect(p.x > 0 && p.x < 1 && p.y > 0 && p.y < 1).toBe(true)
  }
  expect(placeDocs(docs, calm)).toEqual(placed)
})

it('最近更新的几份是岛屿，其余越旧越深', () => {
  const placed = placeDocs([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], calm)
  const islands = placed.filter((p) => p.island)
  expect(islands.length).toBeGreaterThan(3)
  expect(Math.max(...islands.map((p) => p.item))).toBeLessThan(7)
  for (const a of islands)
    for (const b of islands)
      if (a !== b) expect(Math.hypot((a.x - b.x) * 2.1, a.y - b.y)).toBeGreaterThan(0.26)
  const depths = placed.filter((p) => !p.island).map((p) => p.weight)
  expect(depths).toEqual([...depths].sort((a, b) => b - a))
  expect(placeDocs([], calm)).toEqual([])
})

it('标题去掉编号和扩展名', () => {
  expect(shortTitle('41-印章证照管理.md')).toBe('印章证照管理')
  expect(shortTitle('一二三四五六七八九十一二三四五六.pdf')).toHaveLength(14)
  expect(daysSince('2026-12-28T00:00:00Z', Date.parse('2026-12-30T12:00:00Z'))).toBe(2)
})
