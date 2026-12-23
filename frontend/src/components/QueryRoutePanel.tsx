import type { QueryRouteRead } from '@/client/types.gen'

const HINTS: Record<QueryRouteRead['route'], string> = {
  original: '',
  rewrite: '检索前补全了问题',
  hyde: '检索时参考了一段假设答案',
  multi_query: '检索时拆成了多个问题',
}

/** 折叠展示检索前对问题做的改写；没有改写时不显示。 */
export function QueryRoutePanel({ queryRoute }: { queryRoute: QueryRouteRead }) {
  if (queryRoute.route === 'original') return null
  return (
    <details className="obs-disclosure">
      <summary>{HINTS[queryRoute.route]}</summary>
      <div className="obs-disclosure-body">
        {queryRoute.route === 'multi_query' ? (
          <ol>
            {(queryRoute.multi_queries ?? []).map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ol>
        ) : queryRoute.route === 'hyde' ? (
          queryRoute.hyde_answer
        ) : (
          queryRoute.rewritten_query
        )}
      </div>
    </details>
  )
}
