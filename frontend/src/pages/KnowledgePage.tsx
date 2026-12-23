import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Input,
  Pagination,
  Popconfirm,
  Segmented,
  Skeleton,
  Space,
} from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { getWiki, listFacts, reviewFact } from '@/client/sdk.gen'
import type { Decision, FactRead } from '@/client/types.gen'
import { EvidenceButton } from '@/components/Evidence'
import {useLibraries} from '@/api/workspace'
import './knowledge.css'

const labels: Record<string, string> = {
  active: '已发布',
  pending: '待审核',
  archived: '已归档',
  rejected: '已驳回',
}
const short = (x: string) => (x.length > 10 ? x.slice(0, 9) + '…' : x)
const empty: FactRead[] = []

function Network({
  topic,
  rows,
  select,
}: {
  topic: string
  rows: FactRead[]
  select: (s: string) => void
}) {
  const edges = rows.filter((f) => f.relation !== '摘录')
  const [start, setStart] = useState(0)
  const shown = edges.slice(start, start + 6)
  if (!shown.length) return null
  return (
    <div className="kb-map">
      <div className="kb-caption">
        <span>相关实体，点击可打开词条</span>
        {edges.length > 6 && (
          <Button size="small" onClick={() => setStart(start + 6 >= edges.length ? 0 : start + 6)}>
            换一组
          </Button>
        )}
      </div>
      <svg viewBox="0 0 760 294" role="group" aria-label="知识关系图">
        <defs>
          <marker
            id="arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="7"
            markerHeight="7"
            orient="auto-start-reverse"
          >
            <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--obs-border-strong)" />
          </marker>
        </defs>
        {shown.map((f, i) => {
          const forward = f.subject === topic
          const name = forward ? f.target : f.subject
          const side = i % 2 === 0 ? 1 : -1
          const x = 380 + side * 279
          const count = Math.ceil((shown.length - (i % 2)) / 2)
          const y = 147 + (Math.floor(i / 2) - (count - 1) / 2) * 97
          const dx = 380 + side * 85
          const end = x - side * 85
          return (
            <g key={f.id}>
              <path
                d={`M${dx} 147 C ${dx + side * 55} 147 ${end - side * 55} ${y} ${end} ${y}`}
                fill="none"
                stroke="var(--obs-border-strong)"
                strokeWidth="1.4"
                markerEnd={forward ? 'url(#arrow)' : undefined}
                markerStart={!forward ? 'url(#arrow)' : undefined}
              />
              <text
                x={(dx + end) / 2}
                y={(147 + y) / 2 - 9}
                textAnchor="middle"
                fill="var(--obs-muted)"
                fontSize="12.5"
                stroke="var(--obs-surface)"
                strokeWidth={4}
                paintOrder="stroke"
              >
                <title>{f.relation}</title>
                {short(f.relation)}
              </text>
              <g
                role="button"
                aria-label={name}
                tabIndex={0}
                className="kb-node"
                onClick={() => select(name)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') select(name)
                }}
              >
                <title>{name}</title>
                <rect x={x - 83} y={y - 23} width="166" height="46" rx="14" fill="var(--obs-surface-2)" />
                <text x={x} y={y + 5} fill="var(--obs-text-strong)" fontSize="14.5" textAnchor="middle">
                  {short(name)}
                </text>
              </g>
            </g>
          )
        })}
        <rect x="295" y="120" width="170" height="54" rx="16" fill="var(--obs-accent-fill)" />
        <text x="380" y="153" fill="var(--obs-on-accent)" fontSize="16" textAnchor="middle" fontWeight="600">
          {short(topic)}
        </text>
      </svg>
    </div>
  )
}

function Article({ topic, signature }: { topic: string; signature: string }) {
  const query = useQuery({
    queryKey: ['knowledge', 'wiki', topic, signature],
    queryFn: async ({ signal }) => (await getWiki({ query: { topic }, signal })).data!,
    retry: false,
    gcTime: 0,
  })
  if (query.isLoading) return <Skeleton active paragraph={{ rows: 1 }} />
  const page = query.data
  if (!page) return <Alert type="warning" title="暂时写不出综述，可以先看下面的内容和原文。" />
  return (
    <section className="kb-article">
      <div className="kb-caption">{page.method === 'llm' ? '由模型根据原文写成' : '原文摘要'}</div>
      {page.paragraphs.map((para, i) => (
        <div key={i}>
          {para.text}
          {para.sources.map((n) => {
            const anchor = page.anchors[n - 1]
            return anchor ? (
              <EvidenceButton
                key={n}
                documentId={anchor.document_id}
                chunkId={anchor.chunk_id}
                label={String(n)}
                className="obs-cite-pill"
              />
            ) : null
          })}
        </div>
      ))}
    </section>
  )
}

function Source({ f }: { f: FactRead }) {
  return (
    <div className="kb-meta">
      <span>
        {f.name}，版本 {f.version}
        {f.page ? `，第 ${f.page} 页` : ''}
      </span>
      <EvidenceButton documentId={f.document_id} chunkId={f.chunk_id} />
    </div>
  )
}

function Review({ f }: { f: FactRead }) {
  const client = useQueryClient()
  const current = useQuery({
    queryKey: ['knowledge', 'compare', f.subject],
    staleTime: 0,
    queryFn: async () => (await listFacts({ query: { topic: f.subject } })).data!.items,
  })
  const old = current.data?.filter(
    (row) =>
      row.subject === f.subject &&
      row.relation === f.relation &&
      [...row.tags].sort().join('|') === [...f.tags].sort().join('|') &&
      row.target !== f.target,
  )
  const mutation = useMutation({
    mutationFn: (action: Decision['action']) =>
      reviewFact({ path: { fact_id: f.id }, body: { action, revision: f.revision } }),
    onSettled: () => client.invalidateQueries({ queryKey: ['knowledge'] }),
  })
  return (
    <section className="kb-review">
      <h2 className="obs-sec-title">
        {f.subject}的{f.relation}
      </h2>
      <p className="obs-sec-note" style={{ margin: '2px 0 10px' }}>
        {f.tags.length ? `仅 ${f.tags.join('、')} 可见` : '全员可见'}
      </p>
      <div className="obs-diff">
        {old?.map((v) => (
          <div key={v.id} className="obs-diff-del">
            <div>现在：{v.target}</div>
            <Source f={v} />
          </div>
        ))}
        <div className="obs-diff-add">
          <div>
            改为：<strong>{f.target}</strong> {f.effective}
          </div>
          <Source f={f} />
        </div>
      </div>
      <Space wrap>
        <Popconfirm
          title="发布此版本并归档同权限范围内的旧值？"
          onConfirm={() => mutation.mutate(f.state === 'pending' ? 'accept' : 'restore')}
        >
          <Button type="primary" disabled={!current.isSuccess} loading={mutation.isPending}>
            {f.state === 'pending' ? '采用新内容' : '恢复此版本'}
          </Button>
        </Popconfirm>
        {f.state === 'pending' && (
          <Button onClick={() => mutation.mutate('reject')} disabled={mutation.isPending}>
            保留现有内容
          </Button>
        )}
      </Space>
      {mutation.isError && (
        <Alert type="warning" title="没有成功，内容可能已被他人修改，请刷新后再审核。" />
      )}
      <details className="obs-disclosure">
        <summary>操作记录</summary>
        <div className="obs-disclosure-body">
          {f.history.map((h) => (
            <div key={h.at}>
              {new Date(h.at).toLocaleString('zh-CN')}，{h.actor}，{labels[h.state]}
            </div>
          ))}
        </div>
      </details>
    </section>
  )
}

export function KnowledgePage() {
  const {manages:admin}=useLibraries()
  const [params, setParams] = useSearchParams()
  const topic = params.get('topic') ?? ''
  const q = params.get('q') ?? ''
  const page = Math.max(1, Number(params.get('page')) || 1)
  const mode = params.get('state')
  const state = admin && (mode === 'pending' || mode === 'archived') ? mode : 'active'
  const result = useQuery({
    queryKey: ['knowledge', state, q, topic, page],
    queryFn: async () => (await listFacts({ query: { q, topic, page, state } })).data!,
    staleTime: 0,
    refetchInterval: 20000,
  })
  const items = result.data?.items ?? empty
  const select = (name: string) => setParams({ topic: name })
  const degree = new Map<string, number>()
  for (const f of items) {
    for (const name of [f.subject, f.target]) {
      if (f.relation !== '摘录') degree.set(name, (degree.get(name) ?? 0) + 1)
    }
  }
  const subjects = [...new Set(items.map((f) => f.subject))].sort((a,b) => (degree.get(b) ?? 0) - (degree.get(a) ?? 0))
  const focus = topic || subjects[0] || ''
  const rows = items.filter((f) => f.subject === focus || f.target === focus)
  const neighbors = [
    ...new Set(
      rows.filter((f) => f.relation !== '摘录').map((f) => (f.subject === focus ? f.target : f.subject)),
    ),
  ]
  const topics = topic ? [topic, ...neighbors] : subjects
  return (
    <div className="kb">
      <div className="obs-page-head">
        <div className="obs-page-title">
          <h1>词条</h1>
          <span>
            从文档自动整理的词条，每条都附原文。{labels[state]} {result.data?.total ?? 0} 条。
          </span>
        </div>
        <Space wrap>
          {admin && (
            <Segmented
              value={state}
              options={['active', 'pending', 'archived'].map((value) => ({
                value,
                label: labels[value],
              }))}
              onChange={(value) => setParams({ state: value })}
            />
          )}
          <Button icon={<ReloadOutlined />} onClick={() => result.refetch()}>
            刷新
          </Button>
        </Space>
      </div>
      <div className="kb-tools">
        <Input.Search
          key={q}
          defaultValue={q}
          placeholder="搜索实体、关系或摘要"
          allowClear
          maxLength={100}
          onSearch={(value) => setParams({ state, q: value.trim() })}
          style={{ maxWidth: 420 }}
        />
        {(topic || q) && (
          <Button type="link" onClick={() => setParams({ state })}>
            查看全部
          </Button>
        )}
      </div>
      {result.isLoading ? (
        <Skeleton active />
      ) : result.isError ? (
        <Alert type="error" title="加载失败，请刷新重试。" />
      ) : !items.length ? (
        <div className="obs-empty">
          {state === 'active'
            ? '没有找到相关词条。换个关键词，或先上传文档。'
            : `没有${labels[state]}的内容。`}
        </div>
      ) : state !== 'active' ? (
        <div>
          {items.map((f) => (
            <Review key={f.id} f={f} />
          ))}
        </div>
      ) : (
        <div className="kb-grid">
          <div className="kb-index">
            <div className="kb-caption">{topic ? '这个词条和相关词条' : '全部词条'}</div>
            {topics.map((t) => (
              <button key={t} title={t} className={focus === t ? 'chosen' : ''} onClick={() => select(t)}>
                {t}
              </button>
            ))}
          </div>
          <div className="kb-page">
            <h2>{focus}</h2>
            <p className="obs-sec-note">
              来自 {new Set(rows.map((f) => f.document_id)).size} 份文档
            </p>
            <Article
              topic={focus}
              signature={rows.map((f) => f.id + ':' + f.revision + ':' + f.version).join()}
            />
            <Network key={focus + rows.map((f) => f.id).join()} topic={focus} rows={rows} select={select} />
            {rows.map((f) => (
              <article key={f.id}>
                {f.relation !== '摘录' && (
                  <div>
                    <span className="obs-relation-name">
                      {f.subject === focus ? `${f.relation} → ` : `被提到：${f.relation} ← `}
                    </span>
                    <button
                      type="button"
                      className="obs-link"
                      onClick={() => select(f.subject === focus ? f.target : f.subject)}
                    >
                      {f.subject === focus ? f.target : f.subject}
                    </button>
                    {f.effective && <span className="obs-relation-name"> {f.effective}</span>}
                  </div>
                )}
                <p>{f.summary}</p>
                <Source f={f} />
              </article>
            ))}
          </div>
        </div>
      )}
      {(result.data?.total ?? 0) > 100 && (
        <Pagination
          style={{ marginTop: 18 }}
          pageSize={100}
          showSizeChanger={false}
          current={page}
          total={result.data?.total}
          onChange={(p) => setParams({ state, topic, q, page: String(p) })}
        />
      )}
    </div>
  )
}
