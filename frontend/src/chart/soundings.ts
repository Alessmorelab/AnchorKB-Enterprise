/** 把文档排成海图上的测深点。越近更新的越浅，最新的几份露出水面成为岛屿。 */

export interface Sounding {
  /** 占画布宽高的比例，0 到 1 */
  x: number
  y: number
  /** 隆起的高度，1 左右会露出水面 */
  weight: number
  /** 影响范围，占画布高度的比例 */
  spread: number
}

export interface PlacedDoc<T> extends Sounding {
  item: T
  island: boolean
}

/** 画布中央留给提问框的开阔水面，单位同 x、y */
export interface Calm {
  x: number
  y: number
  rx: number
  ry: number
}

const ISLANDS = 7
const ISLAND_GAP = 0.27
/** 按宽高比 2.1 排布，换到其他比例也不会挤在一起 */
const ASPECT = 2.1

/** 固定种子的随机数：同一批文档每次打开位置不变 */
function random(seed: number) {
  let s = seed
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296
    return s / 4294967296
  }
}

export const calmDistance = (calm: Calm, x: number, y: number) =>
  Math.hypot((x - calm.x) / calm.rx, (y - calm.y) / calm.ry)

/** items 须按更新时间从新到旧排列。 */
export function placeDocs<T>(items: T[], calm: Calm): PlacedDoc<T>[] {
  const next = random(items.length * 7919 + 17)
  // 文档越多，每一份的隆起越小，否则叠加后会连成大陆
  const share = Math.min(1, 24 / Math.max(1, items.length))
  const placed: PlacedDoc<T>[] = []
  const settle = (island: boolean, tries: number) => {
    let best = { x: 0, y: 0, gap: -1 }
    for (let n = 0; n < tries; n++) {
      const x = 0.035 + next() * 0.93
      const y = 0.13 + next() * 0.73
      const clear = calmDistance(calm, x, y)
      if (clear < (island ? 1.24 : 1.08)) continue
      // 岛屿有名字，不贴边，也不压住顶部栏
      if (island && (x < 0.075 || x > 0.915 || y < 0.17 || y > 0.72)) continue
      // 数字不写在岛上，也避开岛名
      const shore = (p: Sounding & { island: boolean }) => (p.island && !island ? 0.1 : 0)
      const gap = placed.reduce(
        (min, p) => Math.min(min, Math.hypot((p.x - x) * ASPECT, p.y - y) - shore(p)),
        9,
      )
      if (gap > best.gap) best = { x, y, gap }
    }
    return best
  }
  items.forEach((item, i) => {
    const freshness = 1 - i / Math.max(1, items.length)
    let island = i < ISLANDS
    let spot = settle(island, island ? 240 : 40)
    if (island && spot.gap < ISLAND_GAP) {
      // 没有空位容纳另一座岛，否则会和邻岛连成一片
      island = false
      spot = settle(false, 40)
    }
    if (spot.gap < 0) return
    placed.push({
      item,
      island,
      x: spot.x,
      y: spot.y,
      weight: island ? 0.98 - i * 0.02 : (0.12 + freshness * 0.24) * share,
      spread: island ? 0.05 + (i % 3) * 0.009 : 0.07 + freshness * 0.03,
    })
  })
  return placed
}

/** 去掉编号前缀和扩展名。 */
export function shortTitle(name: string, max = 14): string {
  const title = name.replace(/\.[A-Za-z]{2,8}$/, '').replace(/^\d+[-_.、]\s*/, '')
  return title.length > max ? `${title.slice(0, max - 1)}…` : title
}

export function daysSince(iso: string, now = Date.now()): number {
  return Math.max(0, Math.floor((now - new Date(iso).getTime()) / 86_400_000))
}
