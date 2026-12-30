import { useEffect, useMemo, useRef, useState } from 'react'
import { message as antdMessage } from 'antd'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation } from 'react-router-dom'
import { streamChat } from '@/api/chatStream'
import { conversationsQueryKey, quotaKey } from '@/api/queryKeys'
import { currentId, modes } from '@/api/workspace'
import { useAnchors } from '@/chat/anchors'
import {
  applyChatEvent,
  failMessage,
  fromServerMessage,
  mergeMessages,
  stopMessage,
  type UiMessage,
} from '@/chat/messages'
import { createConversation, getConversation } from '@/client/sdk.gen'
import { useAuthStore } from '@/stores/authStore'

export interface DualResult {
  question: string
  left: UiMessage
  right: UiMessage
}

const localId = (prefix: string) =>
  `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`

function pendingAnswer(prefix: string, mode: string): UiMessage {
  return {
    id: localId(prefix),
    role: 'assistant',
    content: '',
    citations: [],
    status: 'streaming',
    modeLabel: modes[mode] || mode,
  }
}

/** 已经发送过的导航记录。页面重新挂载时，带过来的问题不会再发一遍 */
const consumed = new Set<string>()

/** 一个对话的全部状态：历史、进行中的回答、并排对比，以及新建、切换和停止。 */
export function useChatSession() {
  const queryClient = useQueryClient()
  const userId = useAuthStore((s) => s.user?.id)
  const storageKey = `rag.chat.conversation_id.${userId}.${currentId}`
  const location = useLocation()
  const from = location.state as { question?: string; conversationId?: string } | null
  /** 从别的页面带过来的问题，放进新对话并自动发送 */
  const queued = consumed.has(location.key) ? undefined : from?.question
  const wanted = from?.conversationId

  const [conversationId, setConversationId] = useState<string | null>(() =>
    queued ? null : (wanted ?? localStorage.getItem(storageKey)),
  )
  const [pending, setPending] = useState<UiMessage[]>([])
  const [dual, setDual] = useState<DualResult | null>(null)
  const [isStreaming, setIsStreaming] = useState(false)
  const abort = useRef<AbortController | null>(null)

  const clear = () => {
    setPending([])
    setDual(null)
    useAnchors.getState().reset()
  }

  const creating = useMutation({
    mutationFn: async () => (await createConversation({ body: { title: '新对话' } })).data!,
    onSuccess: async (conversation) => {
      localStorage.setItem(storageKey, conversation.id)
      setConversationId(conversation.id)
      clear()
      queryClient.removeQueries({ queryKey: ['conversation'] })
      await queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
    },
  })

  useEffect(() => {
    if (!conversationId && !creating.isPending) {
      const timer = setTimeout(() => creating.mutate(), 0)
      return () => clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId])

  useEffect(
    () => () => {
      abort.current?.abort()
      useAnchors.getState().reset()
    },
    [],
  )

  const history = useQuery({
    queryKey: ['conversation', conversationId],
    queryFn: async () =>
      (await getConversation({ path: { conversation_id: conversationId! } })).data!,
    enabled: Boolean(conversationId),
  })

  const messages = useMemo<UiMessage[]>(
    () => mergeMessages((history.data?.messages ?? []).map(fromServerMessage), pending),
    [history.data, pending],
  )

  const updateLast = (change: (last: UiMessage) => UiMessage) =>
    setPending((prev) => prev.map((m, i) => (i === prev.length - 1 ? change(m) : m)))

  /** 断开连接后服务端会取消模型调用，不再继续计费。 */
  const stop = () => {
    abort.current?.abort()
    abort.current = null
    setIsStreaming(false)
    updateLast(stopMessage)
    setDual((cur) => cur && { ...cur, left: stopMessage(cur.left), right: stopMessage(cur.right) })
    void queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
  }

  const isEmpty = messages.length === 0 && !dual

  const create = () => {
    abort.current?.abort()
    creating.mutate()
  }

  const select = (id: string) => {
    if (id === conversationId) return
    abort.current?.abort()
    clear()
    setIsStreaming(false)
    localStorage.setItem(storageKey, id)
    setConversationId(id)
  }

  const removed = (id: string) => {
    if (id !== conversationId) return
    abort.current?.abort()
    clear()
    setIsStreaming(false)
    localStorage.removeItem(storageKey)
    setConversationId(null)
    queryClient.removeQueries({ queryKey: ['conversation', id] })
  }

  const compare = async (question: string, id: string, modeA: string, modeB: string) => {
    const ctrl = abort.current!
    const started = performance.now()
    setDual({
      question,
      left: pendingAnswer('dual-left', modeA),
      right: pendingAnswer('dual-right', modeB),
    })
    const side = (key: 'left' | 'right', conversation: string, mode: string) =>
      streamChat({
        mode,
        conversationId: conversation,
        question,
        signal: ctrl.signal,
        onEvent: (ev) =>
          setDual(
            (cur) => cur && { ...cur, [key]: applyChatEvent(cur[key], ev, performance.now() - started) },
          ),
      })
    try {
      const other = (await createConversation({ body: { title: `对比：${question.slice(0, 18)}` } }))
        .data!
      await Promise.all([side('left', other.id, modeA), side('right', id, modeB)])
    } catch (err) {
      if (ctrl.signal.aborted) return
      const text = (err as Error).message || '双路对比请求失败'
      const fail = (m: UiMessage) => (m.status === 'streaming' ? failMessage(m, text) : m)
      setDual((cur) => cur && { ...cur, left: fail(cur.left), right: fail(cur.right) })
      antdMessage.error(text)
    }
  }

  const answer = async (question: string, id: string, mode: string) => {
    const ctrl = abort.current!
    const started = performance.now()
    const user: UiMessage = {
      id: localId('local-user'),
      role: 'user',
      content: question,
      citations: [],
      status: 'done',
    }
    setDual(null)
    setPending((prev) => [...prev, user, pendingAnswer('local-assistant', mode)])
    try {
      await streamChat({
        mode,
        conversationId: id,
        question,
        signal: ctrl.signal,
        onEvent: (event) => {
          if (event.type === 'start' && event.userMessageId) {
            const savedId = event.userMessageId
            setPending((prev) => prev.map((m) => (m.id === user.id ? { ...m, id: savedId } : m)))
          }
          updateLast((last) => applyChatEvent(last, event, performance.now() - started))
        },
      })
      if (ctrl.signal.aborted) return
      await queryClient.invalidateQueries({ queryKey: ['conversation', id] })
      if (abort.current === ctrl) setPending([])
    } catch (err) {
      if (ctrl.signal.aborted) return
      const text = (err as Error).message || '问答请求失败'
      updateLast((last) => failMessage(last, text, performance.now() - started))
    }
  }

  /** 传入 against 时与另一种策略并排作答。 */
  const send = async (text: string, mode: string, against?: string) => {
    const question = text.trim()
    if (!question || !conversationId || isStreaming) return false
    const ctrl = new AbortController()
    abort.current = ctrl
    useAnchors.getState().reset()
    setIsStreaming(true)
    if (against) await compare(question, conversationId, against, mode)
    else await answer(question, conversationId, mode)
    if (abort.current === ctrl) {
      abort.current = null
      setIsStreaming(false)
      void queryClient.invalidateQueries({ queryKey: conversationsQueryKey })
      void queryClient.invalidateQueries({ queryKey: quotaKey })
    }
    return true
  }

  // 等新对话建好后发送一次
  useEffect(() => {
    if (!queued || !conversationId) return
    const timer = setTimeout(() => {
      consumed.add(location.key)
      // 刷新页面也不重发。只清掉浏览器里存的那份，不触发路由更新，否则进行中的回答会被卸载
      window.history.replaceState({ ...window.history.state, usr: null }, '')
      void send(queued, 'auto')
    }, 0)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, conversationId])

  return {
    conversationId,
    messages,
    dual,
    isStreaming,
    isEmpty,
    isLoading: history.isLoading,
    isCreating: creating.isPending,
    send,
    stop,
    create,
    select,
    removed,
  }
}
