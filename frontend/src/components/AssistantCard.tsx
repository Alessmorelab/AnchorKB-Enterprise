import { createContext, useContext, useMemo } from 'react'
import { Alert, Button, Tooltip } from 'antd'
import { CheckOutlined, ReloadOutlined } from '@ant-design/icons'
import ReactMarkdown, { type ExtraProps } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { activeTarget, useAnchors } from '@/chat/anchors'
import { CITATION_HASH_PREFIX, linkifyCitations, type UiMessage } from '@/chat/messages'
import { AgentStepsPanel } from '@/components/AgentStepsPanel'
import { AnswerActions } from '@/components/AnswerActions'
import { gfmComponents } from '@/components/markdownComponents'
import { QueryRoutePanel } from '@/components/QueryRoutePanel'
import { TraceIdPanel } from '@/components/TraceIdPanel'

type Node = ExtraProps['node']

const ordinalOf = (href: unknown) =>
  typeof href === 'string' && href.startsWith(CITATION_HASH_PREFIX)
    ? Number(href.split('-').pop())
    : null

/** 一段话里引用了哪些编号 */
function ordinalsIn(node: Node): number[] {
  const found: number[] = []
  const walk = (children: NonNullable<Node>['children']) => {
    for (const child of children) {
      if (child.type !== 'element') continue
      const n = child.tagName === 'a' ? ordinalOf(child.properties.href) : null
      if (n != null) found.push(n)
      else walk(child.children)
    }
  }
  if (node) walk(node.children)
  return [...new Set(found)]
}

export function AssistantCard({
  message,
  conversationId,
  onRetry,
  onOpenSources,
}: {
  message: UiMessage
  /** 不传则不能评价 */
  conversationId?: string | null
  onRetry?: () => void
  /** 点了引用，或在窄屏上要看出处 */
  onOpenSources?: () => void
}) {
  const { id, citations } = message
  const components = useMemo(
    () => ({
      ...gfmComponents,
      p: ({ node, ...props }: React.ComponentProps<'p'> & ExtraProps) => (
        <Claim
          {...props}
          messageId={id}
          claim={String(node?.position?.start.offset ?? 0)}
          ordinals={ordinalsIn(node)}
        />
      ),
      a: ({ href, children }: React.ComponentProps<'a'>) => {
        const n = ordinalOf(href)
        if (n == null) {
          return (
            <a href={href} target="_blank" rel="noreferrer">
              {children}
            </a>
          )
        }
        return (
          <Cite
            messageId={id}
            ordinal={n}
            available={citations.some((c) => c.ordinal === n)}
            onOpen={onOpenSources}
          />
        )
      },
    }),
    [id, citations, onOpenSources],
  )

  const text = message.content || message.draft || ''
  const isDraft = !message.content && Boolean(message.draft)
  const streaming = message.status === 'streaming'
  const rendered = useMemo(
    () => linkifyCitations(text, citations.length, id),
    [text, citations.length, id],
  )
  const reason = message.verifyResult?.verified === false ? message.verifyResult.reason : null

  return (
    <article className="obs-reply" data-message={id}>
      {message.error && <Alert type="error" title={message.error} style={{ marginBottom: 14 }} />}

      {message.agentSteps && message.agentSteps.length > 0 ? (
        <AgentStepsPanel steps={message.agentSteps} isStreaming={streaming && !message.content} />
      ) : (
        streaming &&
        !text && (
          <div className="obs-working">
            <i className="obs-sonar" />
            正在资料里找
          </div>
        )
      )}

      {isDraft && (
        <div className="obs-working" role="status">
          <i className="obs-sonar" />
          <span>草稿，正在逐句核验，内容可能修改或撤回</span>
        </div>
      )}

      {text && (
        <div className={`obs-answer ${isDraft ? 'draft' : streaming ? 'settle' : ''}`}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
            {rendered}
          </ReactMarkdown>
        </div>
      )}

      {message.status === 'stopped' && !message.content && (
        <p className="obs-reply-meta">已停止生成，这次提问没有保存回答。</p>
      )}

      {onRetry && (message.status === 'stopped' || message.status === 'error') && (
        <Button icon={<ReloadOutlined />} onClick={onRetry} style={{ marginTop: 14 }}>
          重新提问
        </Button>
      )}

      {message.status === 'done' && (
        <div className="obs-reply-foot">
          <div className="obs-reply-meta">
            {message.refused ? (
              <span className="warn">没有足够依据，未作答{reason ? `（${reason}）` : ''}</span>
            ) : (
              message.verifyResult?.verified && (
                <Tooltip title={message.verifyResult.reason || undefined}>
                  <span className="ok">
                    <CheckOutlined /> 已逐句核验
                  </span>
                </Tooltip>
              )
            )}
            {!message.refused && citations.length > 0 && onOpenSources && (
              <button type="button" className="obs-link obs-open-sources" onClick={onOpenSources}>
                查看出处
              </button>
            )}
            {message.modeLabel && <span>{message.modeLabel}</span>}
            {message.latencyMs != null && (
              <span>{(message.latencyMs / 1000).toFixed(1)} 秒</span>
            )}
            {message.cacheHit && <span>来自缓存</span>}
            <TraceIdPanel traceId={message.traceId} traceUrl={message.traceUrl} />
          </div>
          {message.content && <AnswerActions message={message} conversationId={conversationId} />}
        </div>
      )}

      {message.queryRoute && <QueryRoutePanel queryRoute={message.queryRoute} />}
    </article>
  )
}

/** 引用编号所在的那段话，同一编号在别处出现时不会跟着亮 */
const ClaimKey = createContext<string | undefined>(undefined)

/** 一段有出处的话。悬停时连到右侧的出处，出处被悬停时也会亮起。 */
function Claim({
  messageId,
  claim,
  ordinals,
  ...props
}: React.ComponentProps<'p'> & { messageId: string; claim: string; ordinals: number[] }) {
  const lit = useAnchors((s) => {
    const target = activeTarget(s)
    return (
      target?.messageId === messageId &&
      (target.claim ? target.claim === claim : target.ordinals.some((n) => ordinals.includes(n)))
    )
  })
  if (ordinals.length === 0) return <p {...props} />
  const { setHover } = useAnchors.getState()
  return (
    <ClaimKey value={claim}>
      <p
        {...props}
        data-claim={claim}
        className={`obs-claim ${lit ? 'lit' : ''}`}
        onMouseEnter={(e) =>
          setHover({ messageId, claim, ordinals, text: e.currentTarget.textContent ?? '' })
        }
        onMouseLeave={() => setHover(null)}
      />
    </ClaimKey>
  )
}

function Cite({
  messageId,
  ordinal,
  available,
  onOpen,
}: {
  messageId: string
  ordinal: number
  available: boolean
  onOpen?: () => void
}) {
  const claim = useContext(ClaimKey)
  const on = useAnchors((s) => {
    const target = activeTarget(s)
    return (
      target?.messageId === messageId &&
      target.ordinals.includes(ordinal) &&
      (!target.claim || target.claim === claim)
    )
  })
  return (
    <button
      type="button"
      data-cite={ordinal}
      className={`obs-cite-pill ${on ? 'on' : ''}`}
      aria-label={`引用 ${ordinal}`}
      disabled={!available}
      onClick={(e) => {
        useAnchors.getState().pin({
          messageId,
          ordinals: [ordinal],
          ordinal,
          claim,
          text: e.currentTarget.closest('[data-claim]')?.textContent ?? '',
        })
        onOpen?.()
      }}
    >
      {ordinal}
    </button>
  )
}
