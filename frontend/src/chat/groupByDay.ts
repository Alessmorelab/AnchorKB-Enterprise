const DAY = 24 * 60 * 60 * 1000

/** 按本地日期分成今天、昨天、最近 7 天、更早。传入的条目须已按时间倒序。 */
export function groupByDay<T>(
  items: T[],
  at: (item: T) => string,
  now = new Date(),
): [string, T[]][] {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const groups = new Map<string, T[]>()
  for (const item of items) {
    const time = new Date(at(item)).getTime()
    const label =
      time >= today
        ? '今天'
        : time >= today - DAY
          ? '昨天'
          : time >= today - 6 * DAY
            ? '最近 7 天'
            : '更早'
    groups.set(label, [...(groups.get(label) ?? []), item])
  }
  return [...groups]
}
