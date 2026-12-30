import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Button, Skeleton } from 'antd'
import { CloseOutlined, ExpandOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { activeTarget, citedOrdinals, claimsCiting, useAnchors } from '@/chat/anchors'
import { bestSentence, sentences } from '@/chat/excerpt'
import { plainText } from '@/chat/plainText'
import { shortTitle } from '@/chart/soundings'
import { getEvidence } from '@/client/sdk.gen'
import type { CitationRead } from '@/client/types.gen'
import { EvidenceDrawer } from '@/components/Evidence'
import { PdfPage } from '@/components/PdfPage'

interface Props {
  messageId: string
  content: string
  citations: CitationRead[]
  /** 没有出处可列时的说明 */
  note?: string
  /** 窄屏时来源栏盖在正文上，用它返回 */
  onClose: () => void
}

/** 正文右侧的出处。悬停一句回答时，对应的出处亮起；反过来也一样。 */
export function SourceMargin({ messageId, content, citations, note, onClose }: Props) {
  const cited = new Set(citedOrdinals(content))
  const used = citations.filter((c) => cited.has(c.ordinal))
  const rest = citations.filter((c) => !cited.has(c.ordinal))
  // 草稿阶段还没有引用编号，先把检索结果都列出来
  const main = used.length ? used : citations
  const body = useRef<HTMLDivElement>(null)
  const claim = useAnchors((s) => (s.hover?.claim ? s.hover : s.pinned))

  // 把对应的出处滚到看得见的位置
  useEffect(() => {
    const first = claim?.ordinals[0]
    if (first == null) return
    const card = body.current?.querySelector(`[data-source="${first}"]`)
    card?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [claim])

  return (
    <>
      <div className="obs-margin-head">
        <h2>出处</h2>
        <Button
          type="text"
          className="obs-margin-close"
          icon={<CloseOutlined />}
          aria-label="关闭出处"
          onClick={onClose}
        />
      </div>
      <div className="obs-margin-body" data-margin ref={body}>
        {main.length === 0 && <p className="obs-margin-note">{note}</p>}
        {main.map((c) => (
          <Source
            key={c.ordinal}
            citation={c}
            messageId={messageId}
            claims={claimsCiting(content, c.ordinal)}
          />
        ))}
        {used.length > 0 && rest.length > 0 && (
          <details className="obs-margin-rest">
            <summary>还检索到 {rest.length} 段，没有用在回答里</summary>
            {rest.map((c) => (
              <Source key={c.ordinal} citation={c} messageId={messageId} claims="" />
            ))}
          </details>
        )}
      </div>
    </>
  )
}

function Source({
  citation: c,
  messageId,
  claims,
}: {
  citation: CitationRead
  messageId: string
  /** 回答里引用了它的话 */
  claims: string
}) {
  const pointed = (s: Parameters<typeof activeTarget>[0]) => {
    const target = activeTarget(s)
    return target?.messageId === messageId ? target : null
  }
  const lit = useAnchors((s) => Boolean(pointed(s)?.ordinals.includes(c.ordinal)))
  // 指着哪一句，就找那一句的依据；没有指着时，用引用了它的全部内容
  const asked = useAnchors((s) => {
    const target = pointed(s)
    return target?.ordinals.includes(c.ordinal) ? target.text : undefined
  })
  const parts = useMemo(() => sentences(plainText(c.quote)), [c.quote])
  const at = useMemo(() => bestSentence(parts, asked || claims), [parts, asked, claims])
  const dim = useAnchors((s) => Boolean(pointed(s)) && !lit)
  const open = useAnchors(
    (s) => s.pinned?.messageId === messageId && s.pinned.ordinal === c.ordinal,
  )
  const { setHover, pin } = useAnchors.getState()
  const available = Boolean(c.document_id && c.chunk_id)
  const score = c.retrieval_meta?.rerank_score ?? c.retrieval_meta?.vector_score
  const target = { messageId, ordinals: [c.ordinal] }

  return (
    <article
      data-source={c.ordinal}
      className={`obs-source ${lit ? 'lit' : ''} ${dim ? 'dim' : ''} ${open ? 'open' : ''}`}
      onMouseEnter={() => setHover(target)}
      onMouseLeave={() => setHover(null)}
    >
      <button
        type="button"
        className="obs-source-open"
        aria-expanded={open}
        disabled={!available}
        onClick={() => pin(open ? null : { ...target, ordinal: c.ordinal })}
      >
        <span className={`obs-cite-pill ${lit ? 'on' : ''}`}>{c.ordinal}</span>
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
        {!open && (
          <span className="obs-source-quote">
            {at > 0 && '…'}
            {at >= 0 && <mark>{parts[at]!.trim()}</mark>}
            {at >= 0 && parts[at]!.endsWith('\n') && '\n'}
            {parts.slice(at + 1).join('')}
          </span>
        )}
      </button>
      {open && available && (
        <Original
          documentId={c.document_id!}
          chunkId={c.chunk_id!}
          citation={c}
          claim={asked || claims}
        />
      )}
    </article>
  )
}

/** 展开后显示当前的完整原文和 PDF 原页。权限或内容变化时以服务端为准。 */
function Original({
  documentId,
  chunkId,
  citation,
  claim,
}: {
  documentId: string
  chunkId: string
  citation: CitationRead
  claim: string
}) {
  const [full, setFull] = useState(false)
  const quote = useRef<HTMLQuoteElement>(null)
  const meta = citation.retrieval_meta
  const { data: ev, isError } = useQuery({
    queryKey: ['evidence', documentId, chunkId],
    staleTime: 0,
    gcTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (await getEvidence({ path: { document_id: documentId, chunk_id: chunkId }, signal })).data!,
  })
  const parts = useMemo(() => sentences(plainText(ev?.quote ?? '')), [ev])
  const at = bestSentence(parts, claim)
  useEffect(() => {
    const el = quote.current
    const mark = el?.querySelector('mark')
    if (el && mark) el.scrollTop = mark.offsetTop - el.offsetTop - el.clientHeight * 0.3
  }, [ev, at])

  if (isError) return <Alert type="warning" title="原文已变更、被删除，或你当前无权访问。" />
  if (!ev) return <Skeleton active title={false} paragraph={{ rows: 4 }} />
  return (
    <div className="obs-original">
      <blockquote className="obs-quote" ref={quote}>
        {parts.map((part, i) => (i === at ? <mark key={i}>{part}</mark> : part))}
      </blockquote>
      {ev.image && <PdfPage image={ev.image} boxes={ev.boxes} maxHeight="250px" close />}
      {meta?.graph_path && <p className="obs-source-meta">关联路径：{meta.graph_path}</p>}
      <div className="obs-original-foot">
        <Link to={`/documents/${documentId}`} viewTransition>
          打开文档
        </Link>
        {meta?.wiki_topic && (
          <Link to={`/knowledge?topic=${encodeURIComponent(meta.wiki_topic)}`} viewTransition>
            查看词条
          </Link>
        )}
        {ev.image && (
          <button type="button" className="obs-link" onClick={() => setFull(true)}>
            <ExpandOutlined /> 放大原页
          </button>
        )}
        <span>
          版本 {ev.version}
          {ev.ocr && '，扫描识别'}
        </span>
      </div>
      {full && (
        <EvidenceDrawer
          documentId={documentId}
          chunkId={chunkId}
          claim={claim}
          close={() => setFull(false)}
        />
      )}
    </div>
  )
}
