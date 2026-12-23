import { Link } from 'react-router-dom'
import type { CitationRead } from '@/client/types.gen'
import { plainText } from '@/chat/plainText'

const SOURCE_LABELS: Record<string, string> = {
  vector: '语义匹配',
  keyword: '正文匹配',
  title: '标题匹配',
  graph: '图谱关联',
  wiki: '词条',
}

function describe(c: CitationRead): string {
  const meta = c.retrieval_meta
  const score = meta?.rerank_score ?? meta?.vector_score
  return [
    c.page_no && `第 ${c.page_no} 页`,
    score != null && `相关度 ${Math.min(100, Math.round(score * 100))}%`,
    ...(meta?.sources ?? []).map((s) => SOURCE_LABELS[s] ?? s),
    !c.chunk_id && '原文片段已失效',
  ]
    .filter(Boolean)
    .join('，')
}

/** 引用来源列表，问答页与评测详情共用。 */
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
        const meta = c.retrieval_meta
        return (
          <div key={`${c.ordinal}-${c.chunk_id}`} className="obs-source">
            <span className="obs-cite-pill">{c.ordinal}</span>
            <div style={{ minWidth: 0 }}>
              <button
                type="button"
                className="obs-source-open"
                disabled={!c.document_id || !c.chunk_id}
                onClick={() => onSelect(c)}
              >
                <span className="obs-source-name">{c.document_name}</span>
                <span className="obs-source-quote">{plainText(c.quote)}</span>
              </button>
              <div className="obs-source-meta">
                {describe(c)}
                {meta?.wiki_topic && (
                  <>
                    {'，'}
                    <Link to={`/knowledge?topic=${encodeURIComponent(meta.wiki_topic)}`}>
                      查看词条
                    </Link>
                  </>
                )}
              </div>
              {meta?.graph_path && (
                <div className="obs-source-meta">关联路径：{meta.graph_path}</div>
              )}
            </div>
          </div>
        )
      })}
    </>
  )
}
