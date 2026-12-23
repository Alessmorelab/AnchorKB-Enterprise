import { expect, it } from 'vitest'
import { groupByDay } from './groupByDay'

it('按本地日期分组，午夜前后不会错位', () => {
  const now = new Date(2026, 5, 10, 0, 30)
  const at = (y: number, m: number, d: number, h: number, min = 0) =>
    new Date(y, m, d, h, min).toISOString()
  const groups = groupByDay(
    [at(2026, 5, 10, 0, 10), at(2026, 5, 9, 23, 59), at(2026, 5, 4, 8), at(2026, 5, 3, 23)],
    (x) => x,
    now,
  )
  expect(groups.map(([label, items]) => [label, items.length])).toEqual([
    ['今天', 1],
    ['昨天', 1],
    ['最近 7 天', 1],
    ['更早', 1],
  ])
})
