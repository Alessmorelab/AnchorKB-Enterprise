import { describe, expect, it } from 'vitest'
import type { ChatStreamEvent } from '@/api/chatStream'
import {
  applyChatEvent,
  fromServerMessage,
  linkifyCitations,
  mergeMessages,
  stopMessage,
  suggestQuestions,
  type UiMessage,
} from './messages'

const base: UiMessage = {
  id: 'local',
  role: 'assistant',
  content: '',
  citations: [],
  status: 'streaming',
}
const run = (...events: ChatStreamEvent[]) =>
  events.reduce((message, event) => applyChatEvent(message, event, 1234.4), base)
const draft: ChatStreamEvent = { type: 'draft', text: '借用最长九天[1]' }
const end: ChatStreamEvent = { type: 'end', message_id: 'saved', refused: false }

describe('applyChatEvent', () => {
  it('草稿与正文分开保存，核验通过后由正文替换', () => {
    expect(run(draft)).toMatchObject({ draft: '借用最长九天[1]', content: '' })
    const done = run(
      draft,
      { type: 'verify_result', verified: true, reason: 'ok', replacementAnswer: null },
      { type: 'token', delta: '借用最长' },
      { type: 'token', delta: '七天[1]' },
      end,
    )
    expect(done).toMatchObject({
      id: 'saved',
      draft: null,
      content: '借用最长七天[1]',
      status: 'done',
      latencyMs: 1234,
      refused: false,
    })
  })

  it('核验未通过时草稿与引用一并撤下', () => {
    const refused = run(
      draft,
      { type: 'verify_result', verified: false, reason: '无依据', replacementAnswer: '抱歉' },
      end,
    )
    expect(refused).toMatchObject({ draft: null, content: '抱歉', refused: true, citations: [] })
  })

  it('出错或停止后不残留未核验内容', () => {
    const failed = run(draft, { type: 'error', code: 'x', message: '服务不可用' })
    expect(failed).toMatchObject({ draft: null, content: '', status: 'error', error: '服务不可用' })
    expect(stopMessage(run(draft))).toMatchObject({ draft: null, content: '', status: 'stopped' })
    const done = run(end)
    expect(stopMessage(done)).toBe(done)
  })
})

it('刷新历史后仍标明未作答，不依赖拒答文案', () => {
  const message = {
    id: 'a',
    role: 'assistant' as const,
    content: '在你当前可以查阅的资料中，我没有找到足够依据。',
    created_at: '2026-12-30T00:00:00Z',
  }
  expect(fromServerMessage({ ...message, refused: true }).refused).toBe(true)
  expect(fromServerMessage(message).refused).toBe(false)
})

it('历史刷新后不重复显示本地消息', () => {
  const saved = { ...base, id: 'saved', status: 'done' as const }
  const ids = mergeMessages([saved], [{ ...saved }, { ...base, id: 'local-2' }]).map((m) => m.id)
  expect(ids).toEqual(['saved', 'local-2'])
})

it('只为存在的引用生成链接', () => {
  expect(linkifyCitations('甲[1]乙[3]丙[0]', 2, 'm')).toBe('甲[1](#cite-m-1)乙[3]丙[0]')
  expect(linkifyCitations('甲[1]', 0, 'm')).toBe('甲[1]')
})

it('示例问题只来自可见文档', () => {
  expect(suggestQuestions([])).toEqual([])
  expect(suggestQuestions(['01_设备管理.v2.md'])).toEqual(['《设备管理.v2》主要规定了什么？'])
  expect(suggestQuestions(['a.md', 'a.pdf', 'b.md', 'c.md'])).toHaveLength(3)
})
