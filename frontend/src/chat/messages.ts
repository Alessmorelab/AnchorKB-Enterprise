/** 问答消息的状态与转换。不依赖 React，便于单独测试。 */

import type { ChatStreamEvent } from '@/api/chatStream'
import type {
  AgentStep,
  CitationRead,
  MessageRead,
  QueryRouteRead,
  VerifyResultRead,
} from '@/client/types.gen'

export const REFUSAL_ANSWER = '抱歉，知识库中没有找到与该问题相关的可靠依据。'
export const CITATION_HASH_PREFIX = '#cite-'

export type AssistantStatus = 'streaming' | 'done' | 'stopped' | 'error'

export interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  /** 尚未通过核验的草稿。只在核验完成前展示，不会并入 content */
  draft?: string | null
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
  /** 自己对这条回答的评价 */
  feedback?: 'up' | 'down' | null
  /** 已存入服务端，可以评价 */
  saved?: boolean
}

export function applyChatEvent(
  prev: UiMessage,
  event: ChatStreamEvent,
  elapsedMs: number,
): UiMessage {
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
    case 'draft':
      return { ...prev, draft: event.text }
    case 'token':
      return { ...prev, draft: null, content: prev.content + event.delta }
    case 'verify_result': {
      const verifyResult: VerifyResultRead = {
        verified: event.verified,
        reason: event.reason,
      }
      if (!event.verified && event.replacementAnswer) {
        return {
          ...prev,
          draft: null,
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
        id: event.message_id || prev.id,
        saved: Boolean(event.message_id),
        draft: null,
        status: 'done',
        refused: prev.refused || event.refused,
        latencyMs: Math.round(elapsedMs),
      }
    case 'error':
      return failMessage(prev, event.message, elapsedMs)
  }
}

/** 出错或停止时撤下草稿：它没有通过核验，不能当作回答留在页面上。 */
export function failMessage(prev: UiMessage, error: string, elapsedMs?: number): UiMessage {
  return {
    ...prev,
    draft: null,
    status: 'error',
    error,
    latencyMs: elapsedMs == null ? prev.latencyMs : Math.round(elapsedMs),
  }
}

export function stopMessage(prev: UiMessage): UiMessage {
  return prev.status === 'streaming' ? { ...prev, draft: null, status: 'stopped' } : prev
}

export function fromServerMessage(m: MessageRead): UiMessage {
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
    saved: true,
    feedback: m.feedback ?? null,
  }
}

/** 历史刷新后可能已包含本地消息，按服务端 id 去重。 */
export function mergeMessages(history: UiMessage[], pending: UiMessage[]): UiMessage[] {
  const saved = new Set(history.map((m) => m.id))
  return [...history, ...pending.filter((m) => !saved.has(m.id))]
}

export function linkifyCitations(content: string, maxIndex: number, messageId: string): string {
  if (maxIndex <= 0) return content
  return content.replace(/\[(\d+)\]/g, (raw, num: string) => {
    const n = Number(num)
    if (n < 1 || n > maxIndex) return raw
    return `[[${n}]](${CITATION_HASH_PREFIX}${messageId}-${n})`
  })
}

/** 用当前用户可见的文档生成示例问题。 */
export function suggestQuestions(documentNames: string[]): string[] {
  const titles = [
    ...new Set(
      documentNames.map((name) =>
        name.replace(/\.[A-Za-z]{2,8}$/, '').replace(/^\d+[-_.、]\s*/, ''),
      ),
    ),
  ]
  const [first, second, third] = titles
  const questions: string[] = []
  if (first) questions.push(`《${first}》主要规定了什么？`)
  if (second) questions.push(`《${second}》里有哪些关键数字和适用条件？`)
  if (first && third) questions.push(`《${first}》和《${third}》有哪些相互关联的要求？`)
  return questions
}
