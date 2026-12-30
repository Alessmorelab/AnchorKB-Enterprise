import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button, Input, Select, Spin, Switch, Tooltip } from 'antd'
import type { TextAreaRef } from 'antd/es/input/TextArea'
import { useQuery } from '@tanstack/react-query'
import { useLocation } from 'react-router-dom'
import { quotaKey } from '@/api/queryKeys'
import { currentId, modes, useLibraries } from '@/api/workspace'
import { SeaChart } from '@/chart/SeaChart'
import { useAnchors } from '@/chat/anchors'
import { suggestQuestions } from '@/chat/messages'
import { useChatSession } from '@/chat/useChatSession'
import { useStickToBottom } from '@/chat/useStickToBottom'
import { getQuota, listDocuments } from '@/client/sdk.gen'
import { AssistantCard } from '@/components/AssistantCard'
import { AnchorLines } from '@/components/chat/AnchorLines'
import { SourceMargin } from '@/components/chat/SourceMargin'
import { ConversationSidebar } from '@/components/ConversationSidebar'
import { ArrowIcon, ChevronIcon, PanelIcon, PlusIcon } from '@/components/icons'
import { LibraryControl } from '@/components/LibraryControl'
import { SearchButton } from '@/layouts/BasicLayout'

const THREADS_KEY = 'rag.chat.threads'
// “外部工具”是用量统计里的渠道，不是可选的检索策略
const MODES = ['auto', 'hybrid', 'graph', 'agent', 'vector'].map((value) => ({
  value,
  label: modes[value],
}))
const NO_DOCS: never[] = []
const OPEN_WATER = { x: 0.5, y: 0.42, rx: 0.34, ry: 0.4 }

/** 带着问题或指定对话进来时重新开始；只是再点一次导航，则保留正在进行的回答。 */
export function ChatPage() {
  const { key, state } = useLocation()
  const [session, setSession] = useState(key)
  if (state && key !== session) setSession(key)
  return <Chat key={session} />
}

function Chat() {
  const chat = useChatSession()
  const { messages, dual, isStreaming } = chat
  const { current } = useLibraries()

  const [threads, setThreads] = useState(() => {
    const saved = localStorage.getItem(THREADS_KEY)
    return saved ? saved === '1' && window.innerWidth > 860 : window.innerWidth >= 1500
  })
  /** 宽度不够并排时，出处盖在正文上 */
  const [sheet, setSheet] = useState(false)
  const openSheet = useCallback(() => setSheet(true), [])
  const toggleThreads = () => {
    setThreads(!threads)
    localStorage.setItem(THREADS_KEY, threads ? '0' : '1')
  }

  const root = useRef<HTMLDivElement>(null)
  const input = useRef<TextAreaRef>(null)
  const stream = useMemo(() => [messages, dual], [messages, dual])
  const { ref: scroller, onScroll, atBottom, scrollToBottom } = useStickToBottom(stream)

  const answers = useMemo(
    () => (dual ? [dual.left, dual.right] : messages).filter((m) => m.role === 'assistant'),
    [dual, messages],
  )
  const messageId = useAnchors((s) => s.messageId)
  const shown = answers.find((m) => m.id === messageId) ?? answers.at(-1)
  const sources = shown && !shown.refused ? shown.citations : []
  const working = shown?.status === 'streaming'

  // 回答内容变化后原来的位置已经不对，等鼠标再次移动时重新连线
  useEffect(() => useAnchors.getState().setHover(null), [messages])

  // 翻看较早的回答时，右侧跟着换成那一条的出处
  const follow = () => {
    onScroll()
    const el = scroller.current
    if (!el || dual) return
    const line = el.getBoundingClientRect().top + el.clientHeight * 0.45
    const passed = [...el.querySelectorAll<HTMLElement>('[data-message]')].filter(
      (node) => node.getBoundingClientRect().top < line,
    )
    const id = passed.at(-1)?.dataset.message
    if (id) useAnchors.getState().setMessage(id)
  }

  const ask = async (text: string, mode: string, against?: string) => {
    setSheet(false)
    // 两栏并排需要宽度，历史对话先让开
    if (against && window.innerWidth < 1700) setThreads(false)
    scrollToBottom()
    return chat.send(text, mode, against)
  }

  const newConversation = () => {
    // 当前就是空对话时不必再建一个
    if (chat.conversationId && chat.isEmpty) input.current?.focus()
    else chat.create()
    if (window.innerWidth <= 860) setThreads(false)
  }

  return (
    <div className={`obs-chat ${threads ? 'with-threads' : ''}`} ref={root}>
      <header className="obs-chat-bar">
        <Tooltip title={threads ? '收起历史对话' : '历史对话'}>
          <button
            type="button"
            className="obs-rail-tool"
            aria-label="历史对话"
            aria-expanded={threads}
            onClick={toggleThreads}
          >
            <PanelIcon size={20} />
          </button>
        </Tooltip>
        <LibraryControl />
        <span className="obs-chat-gap" />
        <SearchButton />
        <Tooltip title="新建对话">
          <button
            type="button"
            className="obs-rail-tool"
            aria-label="新建对话"
            disabled={chat.isCreating}
            onClick={newConversation}
          >
            <PlusIcon size={20} />
          </button>
        </Tooltip>
      </header>

      {threads && (
        <aside className="obs-threads" aria-label="历史对话">
          <ConversationSidebar
            currentId={chat.conversationId}
            onSelect={(id) => {
              chat.select(id)
              setSheet(false)
              if (window.innerWidth <= 860) setThreads(false)
            }}
            onClose={() => setThreads(false)}
            onDeleted={chat.removed}
          />
        </aside>
      )}

      <div className={`obs-reading ${dual ? 'dual' : ''}`}>
        <div ref={scroller} onScroll={follow} className="obs-reading-scroll" data-reading>
          {chat.isLoading && !dual && <Spin style={{ display: 'block', paddingTop: 80 }} />}
          {!chat.isLoading && chat.isEmpty && (
            <Welcome
              library={current?.name}
              disabled={!chat.conversationId || isStreaming}
              onAsk={(q) => ask(q, 'auto')}
            />
          )}
          {dual && (
            <div className="obs-column">
              <h2 className="obs-question">{dual.question}</h2>
              <div className="obs-dual">
                {[dual.left, dual.right].map((m) => (
                  <div key={m.id}>
                    <h3>{m.modeLabel}</h3>
                    <AssistantCard
                      conversationId={chat.conversationId}
                      message={{ ...m, modeLabel: undefined }}
                      onOpenSources={() => {
                        useAnchors.getState().setMessage(m.id)
                        openSheet()
                      }}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}
          {!dual && messages.length > 0 && (
            <div className="obs-column">
              {messages.map((m, i) =>
                m.role === 'user' ? (
                  <h2 key={m.id} className="obs-question">
                    {m.content}
                  </h2>
                ) : (
                  <AssistantCard
                    key={m.id}
                    conversationId={chat.conversationId}
                    message={m}
                    onOpenSources={openSheet}
                    onRetry={
                      i === messages.length - 1 && messages[i - 1]?.role === 'user'
                        ? () => ask(messages[i - 1]!.content, 'auto')
                        : undefined
                    }
                  />
                ),
              )}
            </div>
          )}
        </div>
        <Composer
          inputRef={input}
          ready={Boolean(chat.conversationId)}
          empty={chat.isEmpty}
          isStreaming={isStreaming}
          onAsk={ask}
          onStop={chat.stop}
          toBottom={atBottom ? undefined : scrollToBottom}
        />
      </div>

      {shown && (
        <aside className={`obs-margin ${sheet ? 'open' : ''}`} aria-label="出处">
          <SourceMargin
            messageId={shown.id}
            content={shown.content || shown.draft || ''}
            citations={sources}
            note={
              working
                ? '找到的原文会列在这里。'
                : shown.refused
                  ? '没有找到能支持回答的原文。'
                  : '这条回答没有引用原文。'
            }
            onClose={() => {
              setSheet(false)
              useAnchors.getState().pin(null)
            }}
          />
        </aside>
      )}
      {!dual && <AnchorLines root={root} />}
    </div>
  )
}

function Welcome({
  library,
  disabled,
  onAsk,
}: {
  library?: string
  disabled: boolean
  onAsk: (question: string) => void
}) {
  const { data } = useQuery({
    queryKey: ['chat-suggestions', currentId],
    queryFn: async () => {
      const res = await listDocuments({ query: { status: 'ready', page_size: 3 } })
      return suggestQuestions((res.data?.items ?? []).map((d) => d.name))
    },
    staleTime: 5 * 60_000,
  })
  return (
    <>
      <SeaChart points={NO_DOCS} calm={OPEN_WATER} className="obs-welcome-sea" />
      <div className="obs-welcome">
        <h1>想查什么？</h1>
        <p>
          回答只依据「{library ?? '当前知识库'}
          」里你能看的资料，每句话都连着原文。资料里没有的，会直接说没有。
        </p>
        {(data ?? []).map((q) => (
          <button key={q} type="button" disabled={disabled} onClick={() => onAsk(q)}>
            {q}
          </button>
        ))}
      </div>
    </>
  )
}

function Composer({
  inputRef,
  ready,
  empty,
  isStreaming,
  onAsk,
  onStop,
  toBottom,
}: {
  inputRef: React.Ref<TextAreaRef>
  ready: boolean
  /** 对话里还没有内容 */
  empty: boolean
  isStreaming: boolean
  onAsk: (text: string, mode: string, against?: string) => Promise<boolean>
  onStop: () => void
  toBottom?: () => void
}) {
  const [draft, setDraft] = useState('')
  const [mode, setMode] = useState('auto')
  const [against, setAgainst] = useState<string>()
  const { data: quota } = useQuery({
    queryKey: quotaKey,
    queryFn: async () => (await getQuota()).data!,
  })
  const left = quota?.daily_limit ? Math.max(0, quota.daily_limit - quota.used) : null

  const submit = () => {
    if (!draft.trim() || !ready || isStreaming) return
    void onAsk(draft, mode, against)
    setDraft('')
  }

  return (
    <div className="obs-composer">
      {toBottom && (
        <Button className="obs-to-bottom" size="small" onClick={toBottom}>
          <ChevronIcon size={16} /> 回到最新
        </Button>
      )}
      <div className="obs-composer-box">
        <Input.TextArea
          ref={inputRef}
          autoFocus={window.innerWidth > 860}
          variant="borderless"
          aria-label="问题"
          placeholder={`${empty ? '问点什么' : '接着问'}，Shift + Enter 换行`}
          autoSize={{ minRows: 1, maxRows: 7 }}
          maxLength={4000}
          disabled={!ready}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              submit()
            }
          }}
        />
        <div className="obs-composer-row">
          <Select
            size="small"
            variant="borderless"
            aria-label="检索策略"
            popupMatchSelectWidth={false}
            disabled={isStreaming}
            value={mode}
            onChange={setMode}
            options={MODES}
          />
          <label className="obs-compare">
            <Switch
              size="small"
              checked={against != null}
              disabled={isStreaming}
              onChange={(on) => setAgainst(on ? 'vector' : undefined)}
            />
            对比
          </label>
          {against != null && (
            <Select
              size="small"
              variant="borderless"
              aria-label="对比的检索策略"
              popupMatchSelectWidth={false}
              disabled={isStreaming}
              value={against}
              onChange={setAgainst}
              options={MODES.filter((o) => o.value !== 'auto')}
            />
          )}
          <span className="obs-composer-note">
            {left != null &&
              left <= 10 &&
              (left > 0 ? `今天还可提问 ${left} 次` : '今天的次数已用完')}
          </span>
          {isStreaming ? (
            <button type="button" className="obs-send stop" aria-label="停止" onClick={onStop}>
              <i />
            </button>
          ) : (
            <button
              type="button"
              className="obs-send"
              aria-label="发送"
              disabled={!ready || !draft.trim()}
              onClick={submit}
            >
              <ArrowIcon size={20} />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
