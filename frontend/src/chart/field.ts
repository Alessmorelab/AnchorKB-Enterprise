import type { Calm, Sounding } from './soundings'

/** 平滑噪声，让海岸线不至于是完美的圆 */
function noise(x: number, y: number): number {
  const hash = (i: number, j: number) => {
    const s = Math.sin(i * 127.1 + j * 311.7) * 43758.5453
    return s - Math.floor(s)
  }
  const i = Math.floor(x)
  const j = Math.floor(y)
  const u = x - i
  const v = y - j
  const a = u * u * (3 - 2 * u)
  const b = v * v * (3 - 2 * v)
  return (
    (hash(i, j) * (1 - a) + hash(i + 1, j) * a) * (1 - b) +
    (hash(i, j + 1) * (1 - a) + hash(i + 1, j + 1) * a) * b
  )
}

/** 由测深点推出整片海底的高度，逐行排列。 */
export function heightField(
  points: Sounding[],
  width: number,
  height: number,
  aspect: number,
  calm?: Calm,
): Float32Array {
  const out = new Float32Array(width * height)
  for (let row = 0; row < height; row++) {
    const y = (row + 0.5) / height
    for (let col = 0; col < width; col++) {
      const x = (col + 0.5) / width
      // 以高度为单位，等高线在任何宽高比下都是圆润的
      const wx = x * aspect
      const bend = noise(wx * 5.5, y * 5.5) - 0.5
      const warpX = wx + bend * 0.07
      const warpY = y + (noise(wx * 5.5 + 40, y * 5.5 + 12) - 0.5) * 0.07
      // 海底自身的起伏，让没有文档的水域也有等深线
      let value =
        (noise(wx * 1.7 + 9, y * 1.7) - 0.36) * 0.42 + (noise(wx * 4.3, y * 4.3 + 7) - 0.5) * 0.1
      for (const p of points) {
        const dx = warpX - p.x * aspect
        const dy = warpY - p.y
        const r2 = (dx * dx + dy * dy) / (2 * p.spread * p.spread)
        if (r2 < 9) value += p.weight * Math.exp(-r2)
      }
      if (calm) {
        const d = Math.hypot((x - calm.x) / calm.rx, (y - calm.y) / calm.ry)
        const t = Math.min(1, Math.max(0, (d - 0.78) / 0.62))
        value *= t * t * (3 - 2 * t)
      }
      out[row * width + col] = value
    }
  }
  return out
}
