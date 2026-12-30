/** 把入库时切开的片段还原成可以直接阅读的样子。 */

export interface Piece {
  section_path?: string | null
  content?: string | null
}

/** 相邻片段会重复几十个字，拼接时去掉重复的部分。 */
export function joinPieces(parts: string[]): string {
  let out = ''
  for (const part of parts) {
    const text = part.trim()
    if (!text) continue
    if (!out) {
      out = text
      continue
    }
    let same = Math.min(200, text.length, out.length)
    while (same > 0 && !out.endsWith(text.slice(0, same))) same--
    if (same >= 6) out += text.slice(same)
    // 从句子中间切开的，直接接上
    else if (/^[。！？；，、]/.test(text)) out += text
    // 同一张表的后续行
    else if (text.startsWith('|') && /(?:^|\n)\|[^\n]*$/.test(out)) out += `\n${text}`
    else out += `\n\n${text}`
  }
  return out
}

/** 按小标题归拢，同一张工作表或同一页幻灯片可能被切成几段。 */
export function groupPieces(pieces: Piece[]): { title: string; lines: string[] }[] {
  const groups: { title: string; parts: string[] }[] = []
  for (const { section_path, content } of pieces) {
    const title = section_path?.trim() ?? ''
    const last = groups.at(-1)
    if (last && last.title === title) last.parts.push(content ?? '')
    else groups.push({ title, parts: [content ?? ''] })
  }
  return groups.map(({ title, parts }) => {
    const lines = joinPieces(parts)
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
    // 正文第一行就是标题，不重复显示
    return { title, lines: lines[0] === title ? lines.slice(1) : lines }
  })
}

const keyOf = (part: string) => {
  const at = part.indexOf('：')
  return at > 0 && at <= 24 ? part.slice(0, at).trim() : ''
}

/** 表格入库时每行写成“列名：值；列名：值”，还原成行和列。不是这种写法时返回 null。 */
export function parseRows(lines: string[]): { columns: string[]; rows: string[][] } | null {
  if (lines.length < 2) return null
  const split = lines.map((line) => line.split('；'))
  const seen = new Map<string, number>()
  for (const parts of split) {
    for (const key of new Set(parts.map(keyOf))) {
      if (key) seen.set(key, (seen.get(key) ?? 0) + 1)
    }
  }
  // 只出现过一次的多半是单元格里自带的冒号
  const enough = lines.length > 3 ? 2 : 1
  const columns = [...seen].filter(([, n]) => n >= enough).map(([key]) => key)
  if (columns.length < 2 || split.some((parts) => !columns.includes(keyOf(parts[0]!)))) return null

  const rows = split.map((parts) => {
    const row = columns.map(() => '')
    let at = 0
    for (const part of parts) {
      const next = columns.indexOf(keyOf(part))
      if (next >= 0 && !row[next]) {
        at = next
        row[at] = part.slice(part.indexOf('：') + 1).trim()
      } else row[at] += `；${part}`
    }
    return row
  })
  return { columns, rows }
}
