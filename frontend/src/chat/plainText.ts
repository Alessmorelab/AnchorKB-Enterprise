const TABLE_RULE = /^[ \t]*\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*(?:\n|$)/gm

/**
 * 去掉 Markdown 标记，只用于展示。
 * Word、PPT 和表格入库时会转成这种写法，原文里并没有。单元格之间的竖线保留，便于看出分栏。
 */
export function plainText(quote: string): string {
  return quote
    .replace(TABLE_RULE, '')
    .replace(/^[ \t]*\|[ \t]*|[ \t]*\|[ \t]*$/gm, '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
}
