import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Button, Pagination, Popconfirm, Segmented, Skeleton } from 'antd'
import { api, useLibraries } from '@/api/workspace'
import { shortTitle } from '@/chart/soundings'
import { getWiki, listFacts, reviewFact } from '@/client/sdk.gen'
import type { Decision, FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import { FactSource } from '@/components/FactSource'
import { SearchIcon } from '@/components/icons'
import { formatTime } from '@/utils/format'

const LABELS: Record<string, string> = {
  active: '已发布',
  pending: '待审核',
  archived: '已归档',
  rejected: '已驳回',
}
const EXCERPT = '摘录'
const PAGE = 100

interface Cluster {
  id: number
  hub: string
  edge_count: number
  top_entities: [string, number][]
  documents: string[]
}

type Pick = (topic: string) => void

export function KnowledgePage() {
  const { manages } = useLibraries()
  const [params, setParams] = useSearchParams()
  const topic = params.get('topic') ?? ''
  const q = params.get('q') ?? ''
  const mode = params.get('state')
  const state = manages && (mode === 'pending' || mode === 'archived') ? mode : 'active'
  const pending = useQuery({
    queryKey: ['knowledge', 'pending-count'],
    enabled: manages,
    queryFn: async () => (await listFacts({ query: { state: 'pending' } })).data!.total,
  })
  const pick: Pick = (name) => {
    setParams({ topic: name })
    window.scrollTo({ top: 0 })
  }

  return (
    <div>
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>词条</h1>
          <span>从文档里自动整理出的人、系统、制度和规则，每一条都能翻到原文。</span>
        </div>
        {manages && (
          <Segmented
            value={state}
            options={[
              { value: 'active', label: '已发布' },
              { value: 'pending', label: pending.data ? `待审核 ${pending.data}` : '待审核' },
              { value: 'archived', label: '已归档' },
            ]}
            onChange={(value) => setParams(value === 'active' ? {} : { state: value })}
          />
        )}
      </div>

      {state !== 'active' ? (
        <Reviews key={state} state={state} />
      ) : (
        <div className="kb-grid">
          <Index selected={topic} pick={pick} search={(text) => setParams({ q: text })} />
          {topic ? (
            <Topic key={topic} topic={topic} pick={pick} />
          ) : q ? (
            <Found key={q} q={q} pick={pick} />
          ) : (
            <Overview pick={pick} />
          )}
        </div>
      )}
    </div>
  )
}

/** 全部实体及其关系数，图谱页也用这一份。 */
function useEntities() {
  const query = useQuery({
    queryKey: ['knowledge', 'graph-full'],
    queryFn: () =>
      api<{ nodes: [string, number][]; relations: [string, number][]; total: number }>(
        'knowledge/graph',
      ),
  })
  const degree = useMemo(() => new Map(query.data?.nodes), [query.data])
  return { ...query, nodes: query.data?.nodes ?? [], degree }
}

/** 左侧索引。输入时在全部词条里即时筛选，回车打开第一条。 */
function Index({
  selected,
  pick,
  search,
}: {
  selected: string
  pick: Pick
  search: (text: string) => void
}) {
  const { nodes, isLoading } = useEntities()
  const [text, setText] = useState('')
  const key = text.trim().toLowerCase()
  const found = key ? nodes.filter(([name]) => name.toLowerCase().includes(key)) : nodes
  const first = found[0]?.[0]

  return (
    <nav className="kb-index" aria-label="词条">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (first && key) pick(first)
          else if (key) search(text.trim())
        }}
      >
        <SearchIcon size={16} />
        <input
          aria-label="查找词条"
          placeholder="查找词条"
          maxLength={100}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </form>
      <div>
        {isLoading && <Skeleton active title={false} paragraph={{ rows: 8 }} />}
        {key && (
          <button type="button" className="kb-index-search" onClick={() => search(text.trim())}>
            在内容里搜索“{text.trim()}”
          </button>
        )}
        {found.slice(0, 80).map(([name, count]) => (
          <button
            key={name}
            type="button"
            title={name}
            aria-current={name === selected || undefined}
            onClick={() => pick(name)}
          >
            <span>{name}</span>
            <small>{count}</small>
          </button>
        ))}
      </div>
    </nav>
  )
}

/** 没选词条时，先看资料大致围绕哪些主题。 */
function Overview({ pick }: { pick: Pick }) {
  const query = useQuery({
    queryKey: ['knowledge', 'communities', 12],
    queryFn: () => api<{ items: Cluster[] }>('knowledge/communities?limit=12'),
  })
  if (query.isError) return <Alert type="error" title="词条加载失败，请刷新重试。" />
  if (!query.data) return <Skeleton active paragraph={{ rows: 10 }} />
  if (query.data.items.length === 0) {
    return (
      <div className="obs-empty">还没有词条。上传内容较丰富的文档后会自动整理出来。</div>
    )
  }
  return (
    <div className="kb-clusters">
      {query.data.items.map((c) => (
        <section key={c.id}>
          <h2>
            <button type="button" onClick={() => pick(c.hub)}>
              {c.hub}
            </button>
          </h2>
          <p>
            {c.top_entities
              .filter(([name]) => name !== c.hub && name.length <= 16)
              .slice(0, 5)
              .map(([name]) => (
                <button key={name} type="button" className="obs-link" onClick={() => pick(name)}>
                  {name}
                </button>
              ))}
          </p>
          <small title={c.documents.map((d) => shortTitle(d, 60)).join('、')}>
            {c.edge_count} 条，来自{shortTitle(c.documents[0] ?? '', 40)}
            {c.documents.length > 1 && '等'}
          </small>
        </section>
      ))}
    </div>
  )
}

function Topic({ topic, pick }: { topic: string; pick: Pick }) {
  const { degree } = useEntities()
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: ['knowledge', 'topic', topic, page],
    queryFn: async () => (await listFacts({ query: { topic, page } })).data!,
    placeholderData: keepPreviousData,
    refetchInterval: 20_000,
  })
  if (query.isError) return <Alert type="error" title="词条加载失败，请刷新重试。" />
  if (!query.data) return <Skeleton active paragraph={{ rows: 10 }} />
  const { items, total } = query.data
  if (items.length === 0) {
    return <div className="obs-empty">没有“{topic}”这个词条，它可能已随文档更新或删除。</div>
  }

  const known = items.filter((f) => f.relation !== EXCERPT)
  const own = known.filter((f) => f.subject === topic)
  const about = known.filter((f) => f.subject !== topic)
  const excerpts = items.filter((f) => f.relation === EXCERPT)
  const near = [...new Set(known.map((f) => (f.subject === topic ? f.target : f.subject)))].filter(
    (name) => name !== topic && name.length <= 18 && (degree.get(name) ?? 0) > 1,
  )

  return (
    <div className="kb-page">
      <h2>{topic}</h2>
      <p className="kb-note">
        {total} 条内容，来自 {new Set(items.map((f) => f.document_id)).size} 份文档
        {known.length > 0 && (
          <Link to={`/graph?topic=${encodeURIComponent(topic)}`} viewTransition>
            在图谱中查看
          </Link>
        )}
      </p>
      <Article topic={topic} signature={items.map((f) => `${f.id}:${f.revision}:${f.version}`).join()} />
      {near.length > 0 && (
        <div className="kb-near">
          {near.slice(0, 14).map((name) => (
            <button key={name} type="button" className="obs-pill" onClick={() => pick(name)}>
              {name}
            </button>
          ))}
        </div>
      )}

      {own.length > 0 && (
        <section>
          <h3>资料里的说法</h3>
          {own.map((f) => (
            <Fact key={f.id} f={f} lead={f.relation}>
              <Entity name={f.target} known={(degree.get(f.target) ?? 0) > 1} pick={pick} />
            </Fact>
          ))}
        </section>
      )}
      {about.length > 0 && (
        <section>
          <h3>别处提到它</h3>
          {about.map((f) => (
            <Fact key={f.id} f={f} lead={f.relation}>
              <Entity name={f.subject} known pick={pick} />
            </Fact>
          ))}
        </section>
      )}
      {excerpts.length > 0 && (
        <section>
          <h3>摘录</h3>
          {excerpts.map((f) => (
            <blockquote key={f.id} className="obs-quote kb-excerpt">
              {f.summary}
              <FactSource f={f} />
            </blockquote>
          ))}
        </section>
      )}
      <Pages page={page} total={total} onChange={setPage} />
    </div>
  )
}

/** 按需生成的综述，每段都标出处。 */
function Article({ topic, signature }: { topic: string; signature: string }) {
  const query = useQuery({
    queryKey: ['knowledge', 'wiki', topic, signature],
    queryFn: async ({ signal }) => (await getWiki({ query: { topic }, signal })).data!,
    retry: false,
    gcTime: 0,
  })
  if (query.isLoading) return <Skeleton active title={false} paragraph={{ rows: 3 }} />
  const page = query.data
  if (!page) return null
  return (
    <div className="kb-article">
      {page.paragraphs.map((para, i) => (
        <p key={i}>
          {para.text}
          {para.sources.map((n) => {
            const anchor = page.anchors[n - 1]
            return anchor ? (
              <EvidenceButton
                key={n}
                documentId={anchor.document_id}
                chunkId={anchor.chunk_id}
                claim={para.text}
                label={String(n)}
                className="obs-cite-pill"
              />
            ) : null
          })}
        </p>
      ))}
      <small>{page.method === 'llm' ? '由模型根据原文写成' : '摘自原文'}</small>
    </div>
  )
}

/** 在内容里搜到的说法，不限于词条名。 */
function Found({ q, pick }: { q: string; pick: Pick }) {
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: ['knowledge', 'search', q, page],
    queryFn: async () => (await listFacts({ query: { q, page } })).data!,
    placeholderData: keepPreviousData,
  })
  if (query.isError) return <Alert type="error" title="搜索失败，请重试。" />
  if (!query.data) return <Skeleton active paragraph={{ rows: 8 }} />
  const { items, total } = query.data
  return (
    <div className="kb-page">
      <h2>“{q}”</h2>
      <p className="kb-note">
        {total ? `${total} 条内容提到它` : '没有内容提到它。换个说法，或直接到问答里提问。'}
      </p>
      <section>
        {items.map((f) => (
          <Fact key={f.id} f={f} lead={f.relation === EXCERPT ? '摘录' : f.relation}>
            <button type="button" className="obs-link" onClick={() => pick(f.subject)}>
              {f.subject}
            </button>
          </Fact>
        ))}
      </section>
      <Pages page={page} total={total} onChange={setPage} />
    </div>
  )
}

function Pages({
  page,
  total,
  onChange,
}: {
  page: number
  total: number
  onChange: (page: number) => void
}) {
  return (
    <Pagination
      style={{ marginTop: 24 }}
      hideOnSinglePage
      showSizeChanger={false}
      pageSize={PAGE}
      current={page}
      total={total}
      onChange={onChange}
    />
  )
}

/** 有别的内容可看的实体才做成链接，单独的取值只是文字。 */
function Entity({ name, known, pick }: { name: string; known: boolean; pick: Pick }) {
  return known ? (
    <button type="button" className="obs-link" onClick={() => pick(name)}>
      {name}
    </button>
  ) : (
    <strong>{name}</strong>
  )
}

function Fact({ f, lead, children }: { f: FactRead; lead: string; children: React.ReactNode }) {
  return (
    <article className="kb-fact">
      <span>{lead}</span>
      <div>
        {children}
        {f.effective && <em>{f.effective} 起</em>}
        {f.summary && f.summary !== f.target && <p>{f.summary}</p>}
        <FactSource f={f} />
      </div>
    </article>
  )
}

function Reviews({ state }: { state: 'pending' | 'archived' }) {
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: ['knowledge', state, page],
    queryFn: async () => (await listFacts({ query: { state, page } })).data!,
    placeholderData: keepPreviousData,
    refetchInterval: 20_000,
  })
  if (query.isError) return <Alert type="error" title="加载失败，请刷新重试。" />
  if (!query.data) return <Skeleton active paragraph={{ rows: 8 }} />
  const { items, total } = query.data
  if (items.length === 0) {
    return (
      <div className="obs-empty">
        {state === 'pending' ? '没有需要审核的内容，各份文档的说法一致。' : '没有归档的内容。'}
      </div>
    )
  }
  return (
    <>
      {items.map((f) => (
        <Review key={f.id} f={f} />
      ))}
      <Pages page={page} total={total} onChange={setPage} />
    </>
  )
}

/** 两份文档说法不同时并排比较，按钮放在各自下方，选哪边就点哪边。 */
function Review({ f }: { f: FactRead }) {
  const client = useQueryClient()
  // 已发布的说法所在段落可能因别的冲突被隔离，按状态 active 会查不到，所以取全部再筛
  const current = useQuery({
    queryKey: ['knowledge', 'compare', f.subject, f.relation],
    staleTime: 0,
    queryFn: async () =>
      (await listFacts({ query: { topic: f.subject, relation: f.relation, state: 'all' } })).data!
        .items,
  })
  const old = current.data?.filter(
    (row) =>
      row.state === 'active' &&
      row.subject === f.subject &&
      [...row.tags].sort().join('|') === [...f.tags].sort().join('|') &&
      row.target !== f.target,
  )
  const mutation = useMutation({
    mutationFn: (action: Decision['action']) =>
      reviewFact({ path: { fact_id: f.id }, body: { action, revision: f.revision } }),
    onSettled: () => client.invalidateQueries({ queryKey: ['knowledge'] }),
  })
  const pending = f.state === 'pending'

  return (
    <section className="kb-review">
      <h2>
        {f.subject}的{f.relation}
      </h2>
      <p className="kb-note">{f.tags.length ? `仅 ${f.tags.join('、')} 可见` : '全员可见'}</p>
      <div className="kb-versus">
        <div>
          <h3>现在用的</h3>
          {!current.data ? (
            <Skeleton active title={false} paragraph={{ rows: 2 }} />
          ) : old!.length === 0 ? (
            <p className="obs-sec-note">目前没有发布任何说法。</p>
          ) : (
            old!.map((v) => <Claim key={v.id} f={v} />)
          )}
          {pending && (
            <Button
              disabled={mutation.isPending}
              onClick={() => mutation.mutate('reject')}
            >
              保留现在的
            </Button>
          )}
        </div>
        <div className="next">
          <h3>{pending ? '新文档里的' : '归档的'}</h3>
          <Claim f={f} />
          <Popconfirm
            placement="bottomLeft"
            title={pending ? '改用新的说法？' : '恢复这个说法？'}
            description="问答会立即按它回答。现在用的那句会归档，同一段里的其他内容不受影响。"
            okText={pending ? '改用' : '恢复'}
            onConfirm={() => mutation.mutate(pending ? 'accept' : 'restore')}
          >
            <Button type="primary" disabled={!current.isSuccess} loading={mutation.isPending}>
              {pending ? '改用新的' : '恢复这个'}
            </Button>
          </Popconfirm>
        </div>
      </div>
      {mutation.isError && (
        <Alert
          type="warning"
          title="没有成功，内容可能已被他人修改，请刷新后再审核。"
          style={{ marginTop: 14 }}
        />
      )}
      {f.history.length > 0 && (
        <details className="obs-disclosure">
          <summary>操作记录</summary>
          <div className="obs-disclosure-body">
            {f.history.map((h) => (
              <div key={h.at}>
                {formatTime(h.at)}，{h.actor}，{LABELS[h.state]}
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  )
}

function Claim({ f }: { f: FactRead }) {
  return (
    <blockquote className="obs-quote">
      <strong>{f.target}</strong>
      {f.effective && <em>{f.effective} 起</em>}
      {f.summary && f.summary !== f.target && <p>{f.summary}</p>}
      <FactSource f={f} />
    </blockquote>
  )
}
