import { useMemo } from 'react'
import { Alert, Button, Spin, Tooltip } from 'antd'
import { CheckOutlined, ReloadOutlined } from '@ant-design/icons'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { CitationRead } from '@/client/types.gen'
import { CITATION_HASH_PREFIX, linkifyCitations, type UiMessage } from '@/chat/messages'
import { AnswerActions } from '@/components/AnswerActions'
import { AgentStepsPanel } from '@/components/AgentStepsPanel'
import { gfmComponents } from '@/components/markdownComponents'
import { QueryRoutePanel } from '@/components/QueryRoutePanel'
import { TraceIdPanel } from '@/components/TraceIdPanel'

export function AssistantCard({
  message,
  conversationId,
  onPickCitation,
  onRetry,
  onShowSources,
}: {
  message: UiMessage
  /** 不传则不能评价 */
  conversationId?: string | null
  onRetry?: () => void
  /** 窄屏没有来源栏，用它打开来源列表 */
  onShowSources?: (all: CitationRead[]) => void
  onPickCitation: (c: CitationRead, all: CitationRead[]) => void
}) {
  const components = useMemo(
    () => ({
      ...gfmComponents,
      a: (props: React.ComponentProps<'a'>) => {
        const href = props.href ?? ''
        if (!href.startsWith(CITATION_HASH_PREFIX)) {
          return <a {...props} target="_blank" rel="noreferrer" />
        }
        const n = Number(href.split('-').pop())
        const matched = message.citations.find((c) => c.ordinal === n)
        return (
          <a
            {...props}
            className="obs-cite-pill"
            onClick={(event) => {
              event.preventDefault()
              if (matched) onPickCitation(matched, message.citations)
            }}
          />
        )
      },
    }),
    [message.citations, onPickCitation],
  )

  const text = message.content || message.draft || ''
  const isDraft = !message.content && Boolean(message.draft)
  const renderedContent = useMemo(
    () => linkifyCitations(text, message.citations.length, message.id),
    [text, message.citations.length, message.id],
  )

  const failedCheck = message.verifyResult?.verified === false

  return (
    <article>
      {message.error && <Alert type="error" title={message.error} style={{ marginBottom: 10 }} />}

      {message.agentSteps && message.agentSteps.length > 0 && (
        <AgentStepsPanel steps={message.agentSteps} isStreaming={message.status === 'streaming'} />
      )}

      {isDraft && (
        <div className="obs-draft-note" role="status">
          <Spin size="small" />
          <span>草稿，正在逐句核验，内容可能修改或撤回</span>
        </div>
      )}

      {text ? (
        <div className={`obs-answer ${isDraft ? 'draft' : ''}`}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
            {renderedContent}
          </ReactMarkdown>
        </div>
      ) : message.status === 'streaming' && !message.agentSteps?.length ? (
        <div className="obs-draft-note">
          <Spin size="small" />
          正在检索
        </div>
      ) : null}

      {message.status === 'stopped' && !message.content && (
        <div className="obs-msg-meta">已停止生成，这次提问没有保存回答。</div>
      )}

      {onRetry && (message.status === 'stopped' || message.status === 'error') && (
        <Button icon={<ReloadOutlined />} onClick={onRetry} style={{ marginTop: 12 }}>
          重新提问
        </Button>
      )}

      {message.status === 'done' && (
        <div className="obs-msg-meta">
          {message.refused ? (
            <span className="warn">
              没有足够依据，未作答
              {failedCheck && message.verifyResult?.reason
                ? `（${message.verifyResult.reason}）`
                : ''}
            </span>
          ) : (
            <>
              {message.verifyResult?.verified && (
                <Tooltip title={message.verifyResult.reason || undefined}>
                  <span className="ok">
                    <CheckOutlined /> 已逐句核验
                  </span>
                </Tooltip>
              )}
              {message.citations.length > 0 && onShowSources && (
                <Button
                  type="link"
                  size="small"
                  className="obs-only-narrow"
                  style={{ padding: 0 }}
                  onClick={() => onShowSources(message.citations)}
                >
                  查看 {message.citations.length} 条来源
                </Button>
              )}
            </>
          )}
          {message.modeLabel && <span>{message.modeLabel}</span>}
          {message.latencyMs != null && <span>{(message.latencyMs / 1000).toFixed(1)}s</span>}
          {message.cacheHit && <span>来自缓存</span>}
          <TraceIdPanel traceId={message.traceId} traceUrl={message.traceUrl} />
        </div>
      )}

      {message.status === 'done' && message.content && (
        <AnswerActions message={message} conversationId={conversationId} />
      )}

      {message.queryRoute && <QueryRoutePanel queryRoute={message.queryRoute} />}
    </article>
  )
}
