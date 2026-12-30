/** 在一段原文里找出支撑某句回答的那一行，让人一眼看到依据，而不是片段的开头。 */

const NUMBER = /\d[\d,.]*/g

function features(text: string): Set<string> {
  const out = new Set<string>()
  for (const n of text.match(NUMBER) ?? []) {
    const value = n.replace(/,/g, '').replace(/\.$/, '')
    if (value) out.add(`#${value}`)
  }
  for (const run of text.match(/[一-鿿]+|[A-Za-z]+/g) ?? []) {
    if (/[A-Za-z]/.test(run)) out.add(run.toLowerCase())
    else for (let i = 0; i + 1 < run.length; i++) out.add(run.slice(i, i + 2))
  }
  return out
}

/** 按行和句号切开，保留分隔符，拼回去与原文一致。 */
export function sentences(text: string): string[] {
  return text.match(/[^\n。！？；]*(?:[。！？；]+|\n+|$)/g)?.filter(Boolean) ?? []
}

/** 与 claim 最吻合的一句的下标，找不到时为 -1。数字吻合比字面吻合更能说明问题。 */
export function bestSentence(parts: string[], claim: string): number {
  const want = features(claim.replace(/《[^》]*》/g, ''))
  let best = -1
  let top = 0
  parts.forEach((part, i) => {
    const have = features(part)
    let score = 0
    for (const f of have) {
      if (want.has(f)) score += f.startsWith('#') ? (f.length > 2 ? 3 : 1.5) : 1
    }
    // 长句天然命中更多，按长度适当折减
    score /= Math.sqrt(8 + have.size)
    if (score > top) {
      top = score
      best = i
    }
  })
  return top >= 0.45 ? best : -1
}
