import { Alert, Button, Skeleton } from 'antd'
import { useInfiniteQuery } from '@tanstack/react-query'
import { listDocumentChunks } from '@/client/sdk.gen'
import type { DocumentRead } from '@/client/types.gen'
import { Paper, PaperMarkdown } from '@/components/Paper'
import { groupPieces, joinPieces, parseRows, type Piece } from '@/utils/documentText'

/**
 * 在网页上直接读提取出来的正文。
 * Word 和文本按段落排版，表格还原成行列，幻灯片一页一张卡片。
 */
export function DocumentText({ doc, pageSize = 40 }: { doc: DocumentRead; pageSize?: number }) {
  const query = useInfiniteQuery({
    queryKey: ['documents', 'text', doc.id, doc.version, doc.updated_at, pageSize],
    enabled: doc.status === 'ready',
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) =>
      (
        await listDocumentChunks({
          path: { document_id: doc.id },
          query: { page: pageParam, page_size: pageSize, full: true },
          signal,
        })
      ).data!,
    getNextPageParam: (last) =>
      last.page * last.page_size < last.total ? last.page + 1 : undefined,
  })

  if (query.isError) return <Alert type="error" title="正文加载失败" />
  if (!query.data) return <Skeleton active paragraph={{ rows: 10 }} />
  const pieces = query.data.pages.flatMap((page) => page.items)
  if (pieces.length === 0) return <div className="obs-empty">没有提取到文字。</div>

  return (
    <>
      <Body name={doc.name} pieces={pieces} />
      {query.hasNextPage && (
        <div className="obs-paper-more">
          <Button loading={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            继续往下读
          </Button>
        </div>
      )}
    </>
  )
}

function Body({ name, pieces }: { name: string; pieces: Piece[] }) {
  const kind = name.split('.').pop()?.toLowerCase()

  if (kind === 'pptx') {
    return (
      <div className="obs-slides">
        {groupPieces(pieces).map((slide, i) => (
          <Paper key={i} className="obs-slide">
            <h2>{slide.title}</h2>
            {slide.lines.map((line, n) => (
              <p key={n} className={line.startsWith('备注：') ? 'note' : ''}>
                {line}
              </p>
            ))}
            <i>{i + 1}</i>
          </Paper>
        ))}
      </div>
    )
  }

  if (kind === 'xlsx' || kind === 'csv') {
    return (
      <Paper>
        {groupPieces(pieces).map((sheet, i) => {
          const table = parseRows(sheet.lines)
          return (
            <section key={i}>
              {sheet.title && <h2>{sheet.title}</h2>}
              {table ? (
                <div className="obs-paper-table">
                  <table>
                    <thead>
                      <tr>
                        {table.columns.map((c) => (
                          <th key={c}>{c}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {table.rows.map((row, n) => (
                        <tr key={n}>
                          {row.map((cell, k) => (
                            <td key={k}>{cell}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                sheet.lines.map((line, n) => <p key={n}>{line}</p>)
              )}
            </section>
          )
        })}
      </Paper>
    )
  }

  const text = joinPieces(pieces.map((p) => p.content ?? ''))
  return (
    <Paper>
      {kind === 'pdf' || kind === 'txt' ? (
        <div style={{ whiteSpace: 'pre-wrap' }}>{text}</div>
      ) : (
        <PaperMarkdown text={text} />
      )}
    </Paper>
  )
}
