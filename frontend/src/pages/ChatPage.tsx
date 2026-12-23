import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, Input, Select, Space, Spin, Switch, message as antdMessage } from 'antd'
import { ArrowUpOutlined, DownOutlined, HistoryOutlined, PauseOutlined, PlusOutlined } from '@ant-design/icons'
import { useLocation, useNavigate } from 'react-router-dom'
import type { TextAreaRef } from 'antd/es/input/TextArea'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createConversation, getConversation, getQuota, listDocuments } from '@/client/sdk.gen'
import type { CitationRead } from '@/client/types.gen'
import { streamChat } from '@/api/chatStream'
import { currentId, modes, useLibraries } from '@/api/workspace'
import { conversationsQueryKey, quotaKey } from '@/api/queryKeys'
import { useAuthStore } from '@/stores/authStore'
import {
  applyChatEvent,
  failMessage,
  fromServerMessage,
  mergeMessages,
  stopMessage,
  suggestQuestions,
  type UiMessage,
} from '@/chat/messages'
import { useStickToBottom } from '@/chat/useStickToBottom'
import { AssistantCard } from '@/components/AssistantCard'
import { ConversationSidebar } from '@/components/ConversationSidebar'
import { EvidenceWorkspacePane } from '@/components/EvidenceWorkspacePane'

const { TextArea } = Input

const STORAGE_KEY_PREFIX = 'rag.chat.conversation_id'
const modeOptions = Object.entries(modes).map(([value, label]) => ({ value, label }))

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

export function ChatPage() {
  const queryClient = useQueryClient()
  const { current } = useLibraries()
  const userId = useAuthStore((s) => s.user?.id)
  const storageKey = `${STORAGE_KEY_PREFIX}.${userId}.${currentId}`

  const [mode, setMode] = useState('auto')
  const [dualMode, setDualMode] = useState(false)
  const [compareMode, setCompareMode] = useState('vector')
  const [dualResult, setDualResult] = useState<DualResult | null>(null)

  const navigate = useNavigate()
  const from = useLocation().state as { question?: string; conversationId?: string } | null
  /** 从首页带过来的问题，放进新对话并自动发送 */
  const queued = from?.question

  const [conversationId, setConversationId] = useState<string | null>(() =>
    queued ? null : (from?.conversationId ?? localStorage.getItem(storageKey)),
  )
  const [draft, setDraft] = useState('')
  const [pendingMessages, setPendingMessages] = useState<UiMessage[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [activeEvidence, setActiveEvidence] = useState<CitationRead | null>(null)
  const [activeCitations, setActiveCitations] = useState<CitationRead[] | null>(null)

  /** 只影响窄屏：历史对话和来源栏是否全屏打开 */
  const [threadsOpen, setThreadsOpen] = useState(false)
  const [sourcesOpen, setSourcesOpen] = useState(false)

  const abortRef = useRef<AbortController | null>(null)
  const inputRef = useRef<TextAreaRef>(null)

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

  const quotaQuery = useQuery({
    queryKey: quotaKey,
    queryFn: async () => (await getQuota()).data!,
  })
  const quota = quotaQuery.data
  const remaining = quota?.daily_limit ? Math.max(0, quota.daily_limit - quota.used) : null

  const allMessages = useMemo<UiMessage[]>(() => {
    const history = (historyQuery.data?.messages ?? []).map(fromServerMessage)
    return mergeMessages(history, pendingMessages)
  }, [historyQuery.data, pendingMessages])

  const latestAssistant = useMemo(
    () => [...allMessages].reverse().find((m) => m.role === 'assistant'),
    [allMessages],
  )

  const panelCitations = activeCitations ?? latestAssistant?.citations ?? []

  const suggestionsQuery = useQuery({
    queryKey: ['chat-suggestions', currentId],
    queryFn: async () => {
      const res = await listDocuments({ query: { status: 'ready', page_size: 3 } })
      return suggestQuestions((res.data?.items ?? []).map((d) => d.name))
    },
    staleTime: 5 * 60_000,
  })

  const streamContent = useMemo(() => [allMessages, dualResult], [allMessages, dualResult])
  const { ref: scrollRef, onScroll, atBottom, scrollToBottom } = useStickToBottom(streamContent)

  useEffect(() => () => abortRef.current?.abort(), [])

  const updateLastPending = (change: (last: UiMessage) => UiMessage) =>
    setPendingMessages((prev) => prev.map((m, i) => (i === prev.length - 1 ? change(m) : m)))

  /** 断开连接后服务端会取消模型调用，不再继续计费。 */
  const handleStop = () => {
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
    updateLastPending(stopMessage)
    setDualResult((cur) =>
      cur ? { ...cur, left: stopMessage(cur.left), right: stopMessage(cur.right) } : cur,
    )
    void queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
  }

  const handleNewConversation = () => {
    // 当前就是空对话时不必再建一个
    if (conversationId && allMessages.length === 0 && !dualResult) {
      inputRef.current?.focus()
      return
    }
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
    scrollToBottom()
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
        const secondaryConv = (
          await createConversation({ body: { title: `对比：${question.slice(0, 18)}` } })
        ).data!
        await Promise.all([
          streamChat({
            mode: compareMode,
            conversationId: secondaryConv.id,
            question,
            signal: ctrl.signal,
            onEvent: (ev) =>
              setDualResult((cur) =>
                cur ? { ...cur, left: applyChatEvent(cur.left, ev, nowMs() - t0) } : cur,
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
                cur ? { ...cur, right: applyChatEvent(cur.right, ev, nowMs() - t0) } : cur,
              )
            },
          }),
        ])
        await queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
        void queryClient.invalidateQueries({ queryKey: quotaKey })
      } catch (err) {
        if (ctrl.signal.aborted) return
        const text = (err as Error).message || '双路对比请求失败'
        const fail = (m: UiMessage) => (m.status === 'streaming' ? failMessage(m, text) : m)
        setDualResult((cur) =>
          cur ? { ...cur, left: fail(cur.left), right: fail(cur.right) } : cur,
        )
        antdMessage.error(text)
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
          if (event.type === 'start' && event.userMessageId) {
            const savedId = event.userMessageId
            setPendingMessages((prev) =>
              prev.map((m) => (m.id === userMsg.id ? { ...m, id: savedId } : m)),
            )
          }
          updateLastPending((last) => applyChatEvent(last, event, nowMs() - t0))
        },
      })
      if (ctrl.signal.aborted) return
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['conversation', conversationId] }),
        queryClient.invalidateQueries({ queryKey: conversationsQueryKey }),
        queryClient.invalidateQueries({ queryKey: quotaKey }),
      ])
      if (abortRef.current === ctrl) setPendingMessages([])
    } catch (err) {
      if (ctrl.signal.aborted) return
      const text = (err as Error).message || '问答请求失败'
      updateLastPending((last) => failMessage(last, text, nowMs() - t0))
    } finally {
      if (abortRef.current === ctrl) {
        setIsStreaming(false)
        abortRef.current = null
      }
    }
  }

  // 只在带来的问题对应的新对话建好后发送一次，刷新页面不会重发
  const sentQueued = useRef(false)
  useEffect(() => {
    if (!queued || !conversationId || sentQueued.current) return
    sentQueued.current = true
    navigate('/chat', { replace: true, state: null })
    void handleSend(queued)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, conversationId])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      handleSend()
    }
  }

  const openCitation = (c: CitationRead, all: CitationRead[]) => {
    setActiveCitations(all)
    setActiveEvidence(c)
    setSourcesOpen(true)
  }

  const showSources = (all: CitationRead[]) => {
    setActiveCitations(all)
    setActiveEvidence(null)
    setSourcesOpen(true)
  }

  const showWelcome = !dualResult && !historyQuery.isLoading && allMessages.length === 0
  const sourcesVisible = panelCitations.length > 0 || activeEvidence != null

  return (
    <div className="obs-chat">
      <div className={`obs-chat-body ${sourcesVisible ? 'with-sources' : ''}`}>
        <aside className={`obs-chat-threads ${threadsOpen ? 'open' : ''}`} aria-label="历史对话">
          <ConversationSidebar
            currentId={conversationId}
            onSelect={(id) => {
              setThreadsOpen(false)
              handleSelectConversation(id)
            }}
            onClose={() => setThreadsOpen(false)}
            onDeleted={handleConversationDeleted}
            onCreateNew={() => {
              setThreadsOpen(false)
              handleNewConversation()
            }}
            isCreating={createMutation.isPending}
          />
        </aside>

        <section className="obs-chat-center">
          <div ref={scrollRef} onScroll={onScroll} className="obs-chat-stream">
            {historyQuery.isLoading && !dualResult && <Spin />}

            {showWelcome && (
              <div className="obs-chat-welcome">
                <h1>想查什么？</h1>
                <p>
                  回答只依据「{current?.name ?? '当前知识库'}
                  」里你有权查看的文档，每句话都标出处。找不到依据时会直接说明，不会猜。
                </p>
                {(suggestionsQuery.data ?? []).map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="obs-suggestion"
                    disabled={isStreaming || !conversationId}
                    onClick={() => handleSend(q)}
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}

            {dualResult && (
              <div className="obs-chat-column wide">
                <div className="obs-msg-user">{dualResult.question}</div>
                <div className="obs-dual-grid">
                  {[dualResult.left, dualResult.right].map((m) => (
                    <div key={m.id} style={{ minWidth: 0 }}>
                      <div className="obs-msg-label">{m.modeLabel}</div>
                      <AssistantCard
                        conversationId={conversationId}
                        message={{ ...m, modeLabel: undefined }}
                        onPickCitation={openCitation}
                        onShowSources={showSources}
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}

            {!dualResult && allMessages.length > 0 && (
              <div className="obs-chat-column">
                {allMessages.map((msg, i) =>
                  msg.role === 'user' ? (
                    <div key={msg.id} className="obs-msg-user">
                      {msg.content}
                    </div>
                  ) : (
                    <AssistantCard
                      key={msg.id}
                      conversationId={conversationId}
                      message={msg}
                      onPickCitation={openCitation}
                      onShowSources={showSources}
                      onRetry={
                        i === allMessages.length - 1 && allMessages[i - 1]?.role === 'user'
                          ? () => handleSend(allMessages[i - 1]?.content)
                          : undefined
                      }
                    />
                  ),
                )}
              </div>
            )}
          </div>

          <div className="obs-chat-composer">
            {!atBottom && (
              <Button
                className="obs-to-bottom"
                size="small"
                icon={<DownOutlined />}
                onClick={scrollToBottom}
              >
                回到底部
              </Button>
            )}
            <div className="obs-composer-box">
              <TextArea
                ref={inputRef}
                variant="borderless"
                aria-label="问题"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="输入问题，Shift + Enter 换行"
                autoSize={{ minRows: 1, maxRows: 7 }}
                disabled={!conversationId}
              />
              <div className="obs-composer-row">
                <div className="obs-composer-options">
                  <Select
                    size="small"
                    variant="borderless"
                    aria-label="检索策略"
                    popupMatchSelectWidth={false}
                    disabled={isStreaming}
                    value={mode}
                    onChange={setMode}
                    options={modeOptions}
                  />
                  <label className="obs-only-wide">
                    <Switch
                      size="small"
                      checked={dualMode}
                      disabled={isStreaming}
                      onChange={setDualMode}
                    />
                    {dualMode ? '对比' : '与另一种策略对比'}
                  </label>
                  {dualMode && (
                    <Select
                      size="small"
                      variant="borderless"
                      aria-label="对比的检索策略"
                      popupMatchSelectWidth={false}
                      disabled={isStreaming}
                      value={compareMode}
                      onChange={setCompareMode}
                      options={modeOptions.filter((o) => o.value !== 'auto')}
                    />
                  )}
                </div>
                <Space>
                  {remaining != null && remaining <= 10 && (
                    <span className="obs-sec-note">
                      {remaining > 0 ? `今天还可提问 ${remaining} 次` : '今天的次数已用完'}
                    </span>
                  )}
                  <Button
                    type="text"
                    className="obs-only-narrow"
                    icon={<HistoryOutlined />}
                    aria-label="历史对话"
                    onClick={() => setThreadsOpen(true)}
                  />
                  <Button
                    type="text"
                    className="obs-only-narrow"
                    icon={<PlusOutlined />}
                    aria-label="新建对话"
                    loading={createMutation.isPending}
                    onClick={handleNewConversation}
                  />
                  {isStreaming ? (
                    <Button
                      className="obs-round"
                      icon={<PauseOutlined />}
                      aria-label="停止"
                      onClick={handleStop}
                    />
                  ) : (
                    <Button
                      type="primary"
                      className="obs-round"
                      aria-label="发送"
                      icon={<ArrowUpOutlined />}
                      onClick={() => handleSend()}
                      disabled={!conversationId || !draft.trim()}
                    />
                  )}
                </Space>
              </div>
            </div>
          </div>
        </section>

        {sourcesVisible && (
          <aside className={`obs-chat-right ${sourcesOpen ? 'open' : ''}`} aria-label="来源">
            <EvidenceWorkspacePane
              citations={panelCitations}
              selected={activeEvidence}
              onSelect={setActiveEvidence}
              onClose={() => setSourcesOpen(false)}
            />
          </aside>
        )}
      </div>
    </div>
  )
}
