import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Button,
  Empty,
  Input,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  Tooltip,
  message as antdMessage,
} from 'antd'
import {
  CheckCircleOutlined,
  PlusOutlined,
  SendOutlined,
  SwapOutlined,
} from '@ant-design/icons'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { createConversation, getConversation } from '@/client/sdk.gen'
import type {
  AgentStep,
  CitationRead,
  MessageRead,
  QueryRouteRead,
  VerifyResultRead,
} from '@/client/types.gen'
import { streamChat, type ChatStreamEvent } from '@/api/chatStream'
import { currentId, modes, useLibraries } from '@/api/workspace'
import { gfmComponents } from '@/components/markdownComponents'
import { conversationsQueryKey } from '@/api/queryKeys'
import { useAuthStore } from '@/stores/authStore'
import { AgentStepsPanel } from '@/components/AgentStepsPanel'
import { ConversationSidebar } from '@/components/ConversationSidebar'
import { EvidenceWorkspacePane } from '@/components/EvidenceWorkspacePane'
import { QueryRoutePanel } from '@/components/QueryRoutePanel'
import { TraceIdPanel } from '@/components/TraceIdPanel'
import { formatApiError } from '@/utils/errors'

const { TextArea } = Input

const STORAGE_KEY_PREFIX = 'rag.chat.conversation_id'
const REFUSAL_ANSWER = '抱歉，知识库中没有找到与该问题相关的可靠依据。'
const SUGGESTIONS = [
  '单笔 2,000 万元非关联采购合同需要哪些层级审批？如果涉及 GPU 算力集群，折旧年限是多少？',
  '星穹 API 网关目前由哪个团队维护？它的上下游依赖关系与核心限流配置是什么？',
  '对比星图数科 2025 年全年与 2026 年上半年营收和研发费用，并计算研发费用率变化',
]

type AssistantStatus = 'streaming' | 'done' | 'error'

interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: CitationRead[]
  queryRoute?: QueryRouteRead | null
  agentSteps?: AgentStep[] | null
  verifyResult?: VerifyResultRead | null
  traceId?: string | null
  traceUrl?: string | null
  cacheHit?: boolean
  refused?: boolean
  status?: AssistantStatus
  error?: string | null
  modeLabel?: string
  latencyMs?: number
}

interface DualResult {
  question: string
  left: UiMessage
  right: UiMessage
}

function nowMs(): number {
  return performance.now()
}

function nextLocalId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}

function applyChatEvent(prev: UiMessage, event: ChatStreamEvent, t0: number): UiMessage {
  switch (event.type) {
    case 'start':
      return {
        ...prev,
        traceId: event.traceId,
        traceUrl: event.traceUrl,
        cacheHit: event.cacheHit,
      }
    case 'query_route':
      return { ...prev, queryRoute: event.queryRoute }
    case 'agent_step':
      return { ...prev, agentSteps: [...(prev.agentSteps ?? []), event.step] }
    case 'agent_steps':
      return { ...prev, agentSteps: event.steps }
    case 'citations':
      return { ...prev, citations: event.citations }
    case 'token':
      return { ...prev, content: prev.content + event.delta }
    case 'verify_result': {
      const verifyResult: VerifyResultRead = {
        verified: event.verified,
        reason: event.reason,
      }
      if (!event.verified && event.replacementAnswer) {
        return {
          ...prev,
          content: event.replacementAnswer,
          citations: [],
          refused: true,
          verifyResult,
        }
      }
      return { ...prev, verifyResult }
    }
    case 'end':
      return {
        ...prev,
        status: 'done',
        refused: prev.refused || event.refused,
        latencyMs: Math.round(nowMs() - t0),
      }
    case 'error':
      return {
        ...prev,
        status: 'error',
        error: event.message,
        latencyMs: Math.round(nowMs() - t0),
      }
  }
}

function fromServerMessage(m: MessageRead): UiMessage {
  return {
    id: m.id,
    role: m.role === 'assistant' ? 'assistant' : 'user',
    content: m.content,
    citations: m.citations ?? [],
    queryRoute: m.query_route ?? null,
    agentSteps: m.agent_steps ?? null,
    verifyResult: m.verify_result ?? null,
    traceId: m.trace_id ?? null,
    traceUrl: m.trace_url ?? null,
    cacheHit: Boolean(m.cache_hit),
    refused: m.role === 'assistant' && m.content === REFUSAL_ANSWER,
    status: 'done',
  }
}

export function ChatPage() {
  const queryClient = useQueryClient()
  const { current } = useLibraries()
  const userId = useAuthStore((s) => s.user?.id)
  const storageKey = `${STORAGE_KEY_PREFIX}.${userId}.${currentId}`

  const [mode, setMode] = useState('auto')
  const [dualMode, setDualMode] = useState(false)
  const [compareMode, setCompareMode] = useState('vector')
  const [dualResult, setDualResult] = useState<DualResult | null>(null)

  const [conversationId, setConversationId] = useState<string | null>(() =>
    localStorage.getItem(storageKey),
  )
  const [draft, setDraft] = useState('')
  const [pendingMessages, setPendingMessages] = useState<UiMessage[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [activeEvidence, setActiveEvidence] = useState<CitationRead | null>(null)
  const [activeCitations, setActiveCitations] = useState<CitationRead[] | null>(null)

  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  const createMutation = useMutation({
    mutationFn: async () => {
      const res = await createConversation({ body: { title: '新对话' } })
      return res.data!
    },
    onSuccess: async (conversation) => {
      localStorage.setItem(storageKey, conversation.id)
      setConversationId(conversation.id)
      setPendingMessages([])
      setDualResult(null)
      setActiveEvidence(null)
      setActiveCitations(null)
      queryClient.removeQueries({ queryKey: ['conversation'] })
      await queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
    },
  })

  useEffect(() => {
    if (!conversationId && !createMutation.isPending) {
      const timer = setTimeout(() => createMutation.mutate(), 0)
      return () => clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId])

  const historyQuery = useQuery({
    queryKey: ['conversation', conversationId],
    queryFn: async () => {
      const res = await getConversation({ path: { conversation_id: conversationId! } })
      return res.data!
    },
    enabled: Boolean(conversationId),
  })

  const allMessages = useMemo<UiMessage[]>(() => {
    const history = (historyQuery.data?.messages ?? []).map(fromServerMessage)
    return [...history, ...pendingMessages]
  }, [historyQuery.data, pendingMessages])

  const latestAssistant = useMemo(
    () => [...allMessages].reverse().find((m) => m.role === 'assistant'),
    [allMessages],
  )

  const panelCitations = activeCitations ?? latestAssistant?.citations ?? []

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [allMessages, dualResult])

  useEffect(() => () => abortRef.current?.abort(), [])

  const handleNewConversation = () => {
    abortRef.current?.abort()
    createMutation.mutate()
  }

  const handleSelectConversation = (id: string) => {
    if (id === conversationId) return
    abortRef.current?.abort()
    setPendingMessages([])
    setDualResult(null)
    setActiveEvidence(null)
    setActiveCitations(null)
    setIsStreaming(false)
    localStorage.setItem(storageKey, id)
    setConversationId(id)
  }

  const handleConversationDeleted = (deletedId: string) => {
    if (deletedId !== conversationId) return
    abortRef.current?.abort()
    setPendingMessages([])
    setDualResult(null)
    setIsStreaming(false)
    localStorage.removeItem(storageKey)
    setConversationId(null)
    queryClient.removeQueries({ queryKey: ['conversation', deletedId] })
  }

  const handleSend = async (overrideQuestion?: string) => {
    const question = (overrideQuestion ?? draft).trim()
    if (!question || !conversationId || isStreaming) return

    setDraft('')
    setActiveEvidence(null)
    setActiveCitations(null)
    setIsStreaming(true)
    const ctrl = new AbortController()
    abortRef.current = ctrl

    if (dualMode) {
      const t0 = nowMs()
      const leftInit: UiMessage = {
        id: nextLocalId('dual-left'),
        role: 'assistant',
        content: '',
        citations: [],
        status: 'streaming',
        modeLabel: modes[compareMode] || compareMode,
      }
      const rightInit: UiMessage = {
        id: nextLocalId('dual-right'),
        role: 'assistant',
        content: '',
        citations: [],
        status: 'streaming',
        modeLabel: modes[mode] || mode,
      }
      setDualResult({ question, left: leftInit, right: rightInit })
      try {
        const secondaryConv = (await createConversation({ body: { title: `对比：${question.slice(0, 18)}` } })).data!
        await Promise.all([
          streamChat({
            mode: compareMode,
            conversationId: secondaryConv.id,
            question,
            signal: ctrl.signal,
            onEvent: (ev) =>
              setDualResult((cur) =>
                cur ? { ...cur, left: applyChatEvent(cur.left, ev, t0) } : cur,
              ),
          }),
          streamChat({
            mode,
            conversationId,
            question,
            signal: ctrl.signal,
            onEvent: (ev) => {
              if (ev.type === 'citations') setActiveCitations(ev.citations)
              setDualResult((cur) =>
                cur ? { ...cur, right: applyChatEvent(cur.right, ev, t0) } : cur,
              )
            },
          }),
        ])
        await queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
      } catch (err) {
        antdMessage.error((err as Error).message || '双路对比请求失败')
      } finally {
        if (abortRef.current === ctrl) {
          setIsStreaming(false)
          abortRef.current = null
        }
      }
      return
    }

    setDualResult(null)
    const t0 = nowMs()
    const userMsg: UiMessage = {
      id: nextLocalId('local-user'),
      role: 'user',
      content: question,
      citations: [],
      status: 'done',
    }
    const assistantMsg: UiMessage = {
      id: nextLocalId('local-assistant'),
      role: 'assistant',
      content: '',
      citations: [],
      status: 'streaming',
      modeLabel: modes[mode] || mode,
    }
    setPendingMessages((prev) => [...prev, userMsg, assistantMsg])

    try {
      await streamChat({
        mode,
        conversationId,
        question,
        signal: ctrl.signal,
        onEvent: (event) => {
          if (event.type === 'citations') setActiveCitations(event.citations)
          setPendingMessages((prev) => {
            if (!prev.length) return prev
            const next = prev.slice()
            const last = next[next.length - 1]
            if (last) next[next.length - 1] = applyChatEvent(last, event, t0)
            return next
          })
        },
      })
      if (ctrl.signal.aborted) return
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['conversation', conversationId] }),
        queryClient.invalidateQueries({ queryKey: conversationsQueryKey }),
      ])
      if (abortRef.current === ctrl) setPendingMessages([])
    } catch (err) {
      const fallback =
        err instanceof Response ? await formatApiError(err) : (err as Error).message
      setPendingMessages((prev) => {
        if (!prev.length) return prev
        const next = prev.slice()
        const last = next[next.length - 1]
        if (last) next[next.length - 1] = { ...last, status: 'error', error: fallback || '请求失败' }
        return next
      })
      antdMessage.error(fallback || '问答请求失败')
    } finally {
      if (abortRef.current === ctrl) {
        setIsStreaming(false)
        abortRef.current = null
      }
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      handleSend()
    }
  }

  const openCitation = (c: CitationRead, all: CitationRead[]) => {
    setActiveCitations(all)
    setActiveEvidence(c)
  }

  return (
    <div className="obs-chat-wrap">
      <div className="obs-chat-toolbar">
        <Space wrap size={10}>
          <strong style={{ fontSize: 15, color: 'var(--obs-text-strong)' }}>智能问答</strong>
          <span className="obs-pill obs-pill-emerald">
            <i className="obs-dot" /> 检索在线 · {current?.name}
          </span>
          <Select
            size="small"
            aria-label="主检索策略"
            disabled={isStreaming}
            style={{ width: 120 }}
            value={mode}
            onChange={setMode}
            options={Object.entries(modes).map(([value, label]) => ({ value, label }))}
          />
          <Space size={6}>
            <SwapOutlined style={{ color: 'var(--obs-muted)' }} />
            <span style={{ fontSize: 12.5, color: 'var(--obs-muted)' }}>双路对比</span>
            <Switch size="small" checked={dualMode} disabled={isStreaming} onChange={setDualMode} />
            {dualMode && (
              <Select
                size="small"
                aria-label="对照检索策略"
                disabled={isStreaming}
                style={{ width: 112 }}
                value={compareMode}
                onChange={setCompareMode}
                options={Object.entries(modes)
                  .filter(([k]) => k !== 'auto')
                  .map(([value, label]) => ({ value, label }))}
              />
            )}
          </Space>
        </Space>
        <Space size={8}>
          <span className="obs-pill">证据 {panelCitations.length}</span>
          <Button
            size="small"
            type="primary"
            icon={<PlusOutlined />}
            loading={createMutation.isPending}
            onClick={handleNewConversation}
          >
            新建对话
          </Button>
        </Space>
      </div>

      <div className="obs-chat-body">
        <aside className="obs-chat-threads">
          <ConversationSidebar
            currentId={conversationId}
            onSelect={handleSelectConversation}
            onDeleted={handleConversationDeleted}
            onCreateNew={handleNewConversation}
            isCreating={createMutation.isPending}
          />
        </aside>

        <section className="obs-chat-center">
          <div ref={scrollRef} className="obs-chat-stream">
            {dualResult ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div className="obs-msg-user">{dualResult.question}</div>
                <div className="obs-dual-grid">
                  <AssistantCard message={dualResult.left} onPickCitation={openCitation} />
                  <AssistantCard message={dualResult.right} onPickCitation={openCitation} />
                </div>
              </div>
            ) : historyQuery.isLoading ? (
              <Spin />
            ) : allMessages.length === 0 ? (
              <div style={{ paddingTop: 48, textAlign: 'center' }}>
                <Empty description="在下方提问，支持点击 [1] 在右侧直接定位 PDF 原页金框，或开启「双路对比」横向对比策略效果" />
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {allMessages.map((msg) =>
                  msg.role === 'user' ? (
                    <div key={msg.id} className="obs-msg-user">
                      {msg.content}
                    </div>
                  ) : (
                    <AssistantCard
                      key={msg.id}
                      message={msg}
                      onPickCitation={openCitation}
                    />
                  ),
                )}
              </div>
            )}
          </div>

          <div className="obs-chat-composer">
            <div className="obs-chip-row">
              {SUGGESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="obs-chip"
                  disabled={isStreaming}
                  onClick={() => handleSend(q)}
                >
                  {q.length > 26 ? q.slice(0, 26) + '…' : q}
                </button>
              ))}
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <TextArea
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="输入企业制度、财报数据或跨文档问题，按 Enter 发送，Shift+Enter 换行"
                autoSize={{ minRows: 2, maxRows: 5 }}
                disabled={!conversationId || isStreaming}
              />
              <Button
                type="primary"
                icon={<SendOutlined />}
                onClick={() => handleSend()}
                loading={isStreaming}
                disabled={!conversationId || !draft.trim()}
                style={{ height: 'auto' }}
              >
                发送
              </Button>
            </div>
          </div>
        </section>

        <aside className="obs-chat-right">
          <EvidenceWorkspacePane
            citations={panelCitations}
            selected={activeEvidence}
            onSelect={setActiveEvidence}
            refused={latestAssistant?.refused}
          />
        </aside>
      </div>
    </div>
  )
}

const CITATION_HASH_PREFIX = '#cite-'

function linkifyCitations(content: string, maxIndex: number, messageId: string): string {
  if (maxIndex <= 0) return content
  return content.replace(/\[(\d+)\]/g, (raw, num: string) => {
    const n = Number(num)
    if (n < 1 || n > maxIndex) return raw
    return `[[${n}]](${CITATION_HASH_PREFIX}${messageId}-${n})`
  })
}

function AssistantCard({
  message,
  onPickCitation,
}: {
  message: UiMessage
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

  const renderedContent = useMemo(
    () => linkifyCitations(message.content, message.citations.length, message.id),
    [message.content, message.citations.length, message.id],
  )

  return (
    <div className="obs-msg-card">
      <div className="obs-msg-head">
        <Space size={8} wrap>
          <span style={{ color: 'var(--obs-emerald)', fontWeight: 600 }}>
            ● {message.modeLabel || '企业 RAG 引擎'}
          </span>
          {message.latencyMs != null && <span>{(message.latencyMs / 1000).toFixed(2)}s</span>}
          {message.cacheHit && <Tag color="cyan">缓存命中</Tag>}
          {message.refused ? (
            <span className="obs-pill obs-pill-amber">证据不足 · 已拒答</span>
          ) : (
            <span className="obs-pill obs-pill-emerald">
              证据 {message.citations.length}
            </span>
          )}
          {message.verifyResult?.verified && (
            <Tooltip title={message.verifyResult.reason || '逐句引用核验通过'}>
              <Tag color="green" icon={<CheckCircleOutlined />}>
                已核引
              </Tag>
            </Tooltip>
          )}
        </Space>
      </div>

      {message.error && (
        <Alert type="error" title={message.error} style={{ marginBottom: 8 }} />
      )}

      {message.refused && (
        <Alert
          type="warning"
          showIcon
          title="未在知识库中找到足够可靠依据"
          description={
            message.verifyResult && message.verifyResult.verified === false
              ? `逐句核验未通过：${message.verifyResult.reason ?? '缺乏引用支撑'}`
              : undefined
          }
          style={{ marginBottom: 10 }}
        />
      )}

      {message.agentSteps && message.agentSteps.length > 0 && (
        <AgentStepsPanel
          steps={message.agentSteps}
          isStreaming={message.status === 'streaming'}
        />
      )}

      {message.content ? (
        <div style={{ fontSize: 13.5, lineHeight: 1.7 }}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
            {renderedContent}
          </ReactMarkdown>
        </div>
      ) : message.status === 'streaming' ? (
        <Space style={{ color: 'var(--obs-muted)' }}>
          <Spin size="small" />
          {message.agentSteps && message.agentSteps.length > 0
            ? '正在汇总跨轮证据并执行逐句引用核验…'
            : '正在执行权限检查、任务规划与多工具检索…'}
        </Space>
      ) : null}

      {message.status === 'done' && (
        <div className="obs-trace-bar">
          <Tag color="blue" style={{ margin: 0 }}>权限检查</Tag>
          <span>→</span>
          <Tag color="purple" style={{ margin: 0 }}>
            {message.agentSteps && message.agentSteps.some((s) => s.action === 'plan')
              ? `Agent · ${message.agentSteps.length} 步`
              : message.queryRoute?.route || 'original'}
          </Tag>
          <span>→</span>
          <Tag color="cyan" style={{ margin: 0 }}>
            证据池 ({message.citations.length})
          </Tag>
          <span>→</span>
          <Tag color={message.refused ? 'orange' : 'green'} style={{ margin: 0 }}>
            {message.refused ? '诚实拒答' : '句级核引'}
          </Tag>
        </div>
      )}

      {message.traceId && (
        <TraceIdPanel traceId={message.traceId} traceUrl={message.traceUrl} />
      )}
      {message.queryRoute && <QueryRoutePanel queryRoute={message.queryRoute} />}
    </div>
  )
}
