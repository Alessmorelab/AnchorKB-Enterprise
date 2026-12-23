/** 去掉 Markdown 标题符号。Word、PPT 中的标题入库时会转成这种写法，原文里并没有。 */
export function plainText(quote: string): string {
  return quote.replace(/^#{1,6}\s+/gm, '')
}
