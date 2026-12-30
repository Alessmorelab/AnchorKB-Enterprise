import type { CitationRead } from '@/client/types.gen'
import { plainText } from '@/chat/plainText'
import { shortTitle } from '@/chart/soundings'

/** 引用来源列表，用于评测详情。问答页使用带锚线的 SourceMargin。 */
export function SourceList({
  citations,
  onSelect,
}: {
  citations: CitationRead[]
  onSelect: (c: CitationRead) => void
}) {
  return (
    <>
      {citations.map((c) => {
        const score = c.retrieval_meta?.rerank_score ?? c.retrieval_meta?.vector_score
        return (
          <article key={`${c.ordinal}-${c.chunk_id}`} className="obs-source">
            <button
              type="button"
              className="obs-source-open"
              disabled={!c.document_id || !c.chunk_id}
              onClick={() => onSelect(c)}
            >
              <span className="obs-cite-pill">{c.ordinal}</span>
              <span className="obs-source-name">{shortTitle(c.document_name, 60)}</span>
              <span className="obs-source-meta">
                {[
                  c.page_no && `第 ${c.page_no} 页`,
                  score != null && `相关度 ${Math.min(100, Math.round(score * 100))}%`,
                  !c.chunk_id && '原文已失效',
                ]
                  .filter(Boolean)
                  .join('，')}
              </span>
              <span className="obs-source-quote">{plainText(c.quote)}</span>
            </button>
          </article>
        )
      })}
    </>
  )
}
