import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Pagination,
  Popconfirm,
  Segmented,
  Skeleton,
  Space,
  Tag,
} from 'antd'
import { ApartmentOutlined, ArrowRightOutlined, FileTextOutlined, ReloadOutlined } from '@ant-design/icons'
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
        <span>
          <ApartmentOutlined /> 关系图谱 · 点击节点展开
        </span>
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
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#488ba2" />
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
                stroke="#488ba2"
                strokeWidth="1.8"
                markerEnd={forward ? 'url(#arrow)' : undefined}
                markerStart={!forward ? 'url(#arrow)' : undefined}
              />
              <text
                x={(dx + end) / 2}
                y={(147 + y) / 2 - 9}
                textAnchor="middle"
                fill="var(--obs-muted)"
                fontSize="12.5"
                stroke="var(--obs-bg)"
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
                <rect x={x - 83} y={y - 23} width="166" height="46" rx="12" fill="var(--obs-surface)" stroke="#3b82f6" />
                <text x={x} y={y + 5} fill="var(--obs-text-strong)" fontSize="14.5" textAnchor="middle">
                  {short(name)}
                </text>
              </g>
            </g>
          )
        })}
        <rect x="295" y="120" width="170" height="54" rx="14" fill="#143d63" />
        <text x="380" y="153" fill="white" fontSize="16" textAnchor="middle" fontWeight="600">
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
  if (!page) return <Alert type="warning" message="暂时无法编写综述，可继续查看下方事实及原文。" />
  return (
    <section className="kb-article">
      <div className="kb-caption">{page.method === 'llm' ? '模型综述' : '原文摘要'}</div>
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
                label={'[' + n + ']'}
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
      <FileTextOutlined />{' '}
      <span>
        {f.name} · v{f.version}
        {f.page ? ' · 第 ' + f.page + ' 页' : ''}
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
    <Card
      size="small"
      title={f.subject + ' · ' + f.relation}
      extra={<Tag>{f.tags.join(' / ') || '公开'}</Tag>}
    >
      <div className="obs-diff">
        {old?.map((v, idx) => (
          <div key={v.id} className="obs-diff-del">
            <div>
              - [{idx + 1}] {f.subject} · {f.relation}: {v.target}
            </div>
            <Source f={v} />
          </div>
        ))}
        <div className="obs-diff-add">
          <div>
            + [新提案] {f.subject} · {f.relation}: <strong>{f.target}</strong> {f.effective}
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
            {f.state === 'pending' ? '批准发布' : '恢复此版本'}
          </Button>
        </Popconfirm>
        {f.state === 'pending' && (
          <Button onClick={() => mutation.mutate('reject')} disabled={mutation.isPending}>
            驳回
          </Button>
        )}
        <span className="kb-muted">修订 {f.revision}</span>
      </Space>
      {mutation.isError && <Alert type="warning" message="审核未成功，请核对最新版本。" />}
      <details>
        <summary>操作记录</summary>
        {f.history.map((h) => (
          <p key={h.at}>
            {new Date(h.at).toLocaleString()} {h.actor} {labels[h.state]}
          </p>
        ))}
      </details>
    </Card>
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
      <div className="kb-head">
        <div>
          <h1>Wiki 百科</h1>
          <div className="kb-muted">
            自动编译实体词条、来源溯源与红绿 Diff 冲突审批 · {result.data?.total ?? 0} 条{labels[state]}事实
          </div>
        </div>
        <Space wrap>
          {admin && (
            <Segmented
              value={state}
              options={['active', 'pending', 'archived'].map((value) => ({ value, label: labels[value] }))}
              onChange={(value) => setParams({ state: value })}
            />
          )}
          <Button aria-label="刷新" icon={<ReloadOutlined />} onClick={() => result.refetch()} />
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
        <Alert type="error" message="知识加载失败，请刷新。" />
      ) : !items.length ? (
        <Card>
          <Empty
            description={
              state === 'active'
                ? '暂无匹配的知识，试试其他关键词或上传文档'
                : '暂无' + labels[state] + '条目'
            }
          />
        </Card>
      ) : state !== 'active' ? (
        <div className="kb-reviews">
          {items.map((f) => (
            <Review key={f.id} f={f} />
          ))}
        </div>
      ) : (
        <div className="kb-grid">
          <div className="kb-index">
            <div className="kb-caption">{topic ? '当前主题与关联实体' : '主题目录'}</div>
            {topics.map((t) => (
              <button key={t} title={t} className={focus === t ? 'chosen' : ''} onClick={() => select(t)}>
                {t}
              </button>
            ))}
          </div>
          <div className="kb-page">
            <div className="kb-caption">
              WIKI / {new Set(rows.map((f) => f.document_id)).size} 份来源文档
            </div>
            <h2>{focus}</h2>
            <Article
              topic={focus}
              signature={rows.map((f) => f.id + ':' + f.revision + ':' + f.version).join()}
            />
            <Network key={focus + rows.map((f) => f.id).join()} topic={focus} rows={rows} select={select} />
            {rows.map((f) => (
              <article key={f.id}>
                <Space wrap>
                  <Tag color={f.subject === focus ? 'blue' : 'cyan'}>
                    {f.subject === focus ? f.relation : '反向引用'}
                  </Tag>
                  {f.relation !== '摘录' && (
                    <button
                      className="kb-link"
                      onClick={() => select(f.subject === focus ? f.target : f.subject)}
                    >
                      {f.subject === focus ? f.target : f.subject} <ArrowRightOutlined />
                    </button>
                  )}
                  <span className="kb-muted">
                    {f.method === 'llm' ? '模型编写' : '规则提取'} {f.effective}
                  </span>
                </Space>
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
