import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Alert, Pagination, Select, Skeleton } from 'antd'
import { api } from '@/api/workspace'
import type { FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import { FactSource } from '@/components/FactSource'
import { GraphChart, type GraphData, type GraphEdge } from '@/graph/GraphChart'
import type { GraphNode } from '@/graph/layout'

interface Course {
  found: boolean
  hops: number
  nodes: string[]
  steps: {
    from: string
    to: string
    subject: string
    relation: string
    target: string
    document_id: string
    document_name: string
    chunk_id: string
  }[]
}

const PAGE = 100

export function GraphPage() {
  const [params, setParams] = useSearchParams()
  const [relation, setRelation] = useState<string | null>(null)
  const entities = useQuery({
    queryKey: ['knowledge', 'graph-full'],
    queryFn: () =>
      api<{ nodes: [string, number][]; relations: [string, number][]; total: number }>(
        'knowledge/graph',
      ),
  })
  const names = useMemo(() => entities.data?.nodes ?? [], [entities.data])
  const known = useMemo(() => new Set(names.map(([name]) => name)), [names])
  const topic = params.get('topic') || names[0]?.[0] || ''
  const goal = params.get('to') ?? ''

  const select = (name: string) => {
    setRelation(null)
    setParams({ topic: name })
  }

  const around = useQuery({
    queryKey: ['knowledge', 'subgraph', topic, relation],
    enabled: Boolean(topic),
    placeholderData: keepPreviousData,
    queryFn: () =>
      api<{ center: string; nodes: GraphNode[]; edges: GraphEdge[] }>(
        'knowledge/subgraph?' +
          new URLSearchParams({ topic, relation: relation ?? '', max_nodes: '36' }),
      ),
  })
  const course = useQuery({
    queryKey: ['knowledge', 'path', topic, goal],
    enabled: Boolean(topic && goal && topic !== goal),
    queryFn: () =>
      api<Course>('knowledge/path?' + new URLSearchParams({ source: topic, target: goal })),
  })
  const route = course.data?.found ? course.data : null

  // 路径经过的实体不一定在中心周围，补进来一起排布
  const data = useMemo<GraphData>(() => {
    const nodes = new Map((around.data?.nodes ?? []).map((n) => [n.id, n]))
    const edges = [...(around.data?.edges ?? [])]
    route?.nodes.forEach((id, i) => {
      if (!nodes.has(id)) nodes.set(id, { id, degree: 2, hop: Math.min(2, i) })
    })
    for (const s of route?.steps ?? []) {
      const drawn = edges.some(
        (e) =>
          (e.source === s.from && e.target === s.to) || (e.source === s.to && e.target === s.from),
      )
      if (!drawn) edges.push({ source: s.subject, target: s.target, relation: s.relation })
    }
    return {
      center: around.data?.center ?? '',
      nodes: [...nodes.values()],
      edges,
      course: route?.nodes ?? [],
    }
  }, [around.data, route])

  const options = useMemo(
    () => names.map(([name, count]) => ({ value: name, label: `${name}（${count}）` })),
    [names],
  )

  if (entities.isError) return <Alert type="error" title="图谱加载失败，请刷新重试。" />
  if (entities.data && names.length === 0) {
    return (
      <div className="obs-empty">
        这个知识库还没有提取出实体。上传内容较丰富的文档后，图谱会自动生成。
      </div>
    )
  }

  return (
    <div className="obs-graph">
      <GraphChart data={data} onSelect={select} />

      <div className="obs-graph-tools">
        <h1>图谱</h1>
        <p>
          {names.length.toLocaleString()} 个实体，{(entities.data?.total ?? 0).toLocaleString()}{' '}
          条关系。点一个实体，以它为中心。
        </p>
        <Select
          showSearch={{ optionFilterProp: 'value' }}
          aria-label="中心实体"
          loading={entities.isLoading}
          value={topic || undefined}
          options={options}
          onChange={select}
        />
        <Select
          allowClear
          showSearch={{ optionFilterProp: 'value' }}
          aria-label="和另一个实体的关系"
          placeholder="它和谁有什么关系？"
          value={goal || undefined}
          options={options.filter((o) => o.value !== topic)}
          onChange={(value?: string) => setParams(value ? { topic, to: value } : { topic })}
        />
      </div>

      <aside className="obs-graph-panel">
        {goal && course.data && <Route topic={topic} goal={goal} course={course.data} />}
        {topic && (
          <Relations
            key={topic}
            topic={topic}
            relation={relation}
            setRelation={setRelation}
            known={known}
            select={select}
          />
        )}
      </aside>
    </div>
  )
}

/** 从一个实体到另一个实体的每一步，都能翻到依据。 */
function Route({ topic, goal, course }: { topic: string; goal: string; course: Course }) {
  if (!course.found) {
    return (
      <section className="obs-route">
        <h2>没有找到关联</h2>
        <p>
          “{topic}”和“{goal}”在 5 步内没有关系。
        </p>
      </section>
    )
  }
  return (
    <section className="obs-route">
      <h2>{course.hops === 1 ? '直接相关' : `隔着 ${course.hops - 1} 个实体`}</h2>
      <ol>
        {course.steps.map((s, i) => (
          <li key={i}>
            <strong>{s.from}</strong>
            <span>
              {s.subject === s.from ? `${s.relation} →` : `← ${s.relation}`}
              {s.document_id && (
                <EvidenceButton
                  documentId={s.document_id}
                  chunkId={s.chunk_id}
                  claim={`${s.subject}${s.relation}${s.target}`}
                  label="原文"
                />
              )}
            </span>
          </li>
        ))}
        <li>
          <strong>{course.nodes.at(-1)}</strong>
        </li>
      </ol>
    </section>
  )
}

function useFacts(topic: string, relation: string | null, page: number) {
  return useQuery({
    queryKey: ['knowledge', 'neighborhood', topic, relation, page],
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
    queryFn: () =>
      api<{ items: FactRead[]; total: number }>(
        'knowledge/facts?' +
          new URLSearchParams({
            topic,
            relation: relation ?? '',
            page: String(page),
            edges_only: 'true',
          }),
      ),
  })
}

function Relations({
  topic,
  relation,
  setRelation,
  known,
  select,
}: {
  topic: string
  relation: string | null
  setRelation: (relation: string | null) => void
  /** 图谱里的实体。日期、数值不在其中，只显示文字 */
  known: Set<string>
  select: (name: string) => void
}) {
  const [page, setPage] = useState(1)
  const all = useFacts(topic, null, 1)
  const facts = useFacts(topic, relation, page)
  const kinds = useMemo(() => {
    const count = new Map<string, number>()
    for (const f of all.data?.items ?? []) count.set(f.relation, (count.get(f.relation) ?? 0) + 1)
    return [...count].sort((a, b) => b[1] - a[1])
  }, [all.data])
  const total = facts.data?.total ?? 0

  return (
    <section>
      <h2>{topic}</h2>
      <p className="obs-graph-note">
        {total} 条关系
        <Link to={`/knowledge?topic=${encodeURIComponent(topic)}`} viewTransition>
          查看词条
        </Link>
      </p>
      {kinds.length > 2 && (
        <Select
          allowClear
          showSearch
          size="small"
          aria-label="按关系筛选"
          placeholder="全部关系"
          value={relation ?? undefined}
          options={kinds.map(([kind, n]) => ({ value: kind, label: `${kind}（${n}）` }))}
          onChange={(value?: string) => {
            setPage(1)
            setRelation(value ?? null)
          }}
          style={{ width: '100%', marginBottom: 6 }}
        />
      )}
      {!facts.data ? (
        <Skeleton active title={false} paragraph={{ rows: 6 }} />
      ) : (
        facts.data.items.map((f) => {
          const out = f.subject === topic
          const other = out ? f.target : f.subject
          return (
            <article key={f.id} className="obs-relation">
              <span>{out ? f.relation : `被提到：${f.relation}`}</span>
              {known.has(other) ? (
                <button type="button" className="obs-link" onClick={() => select(other)}>
                  {other}
                </button>
              ) : (
                <strong>{other}</strong>
              )}
              {f.summary && f.summary !== f.target && <p>{f.summary}</p>}
              <FactSource f={f} />
            </article>
          )
        })
      )}
      <Pagination
        size="small"
        hideOnSinglePage
        showSizeChanger={false}
        current={page}
        pageSize={PAGE}
        total={total}
        onChange={setPage}
        style={{ marginTop: 14 }}
      />
    </section>
  )
}
