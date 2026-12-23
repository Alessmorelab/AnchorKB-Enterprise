import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { streamChat, type ChatStreamEvent } from './chatStream'

const encode = (text: string) => new TextEncoder().encode(text)
const sse = (event: string, data: object) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`

function respond(body: BodyInit | null, init: ResponseInit = {}) {
  const fetchMock = vi.fn(
    async () =>
      new Response(body, { headers: { 'content-type': 'text/event-stream' }, ...init }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function collect(signal?: AbortSignal) {
  const events: ChatStreamEvent[] = []
  await streamChat({
    conversationId: 'c',
    question: 'q',
    signal,
    onEvent: (event) => events.push(event),
  })
  return events
}

beforeEach(() => sessionStorage.setItem('kb', '7'))
afterEach(() => vi.unstubAllGlobals())

it('解析事件并带上知识库标识', async () => {
  const fetchMock = respond(
    sse('message_start', { user_message_id: 'u', trace_id: 't' }) +
      sse('draft', { text: '草稿', attempt: 1 }) +
      sse('token', { delta: '正文' }) +
      sse('message_end', { message_id: 'a', refused: false }),
  )
  const events = await collect()
  expect(events.map((e) => e.type)).toEqual(['start', 'draft', 'token', 'end'])
  expect(events[0]).toMatchObject({ userMessageId: 'u', traceId: 't' })
  const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
  expect((init.headers as Record<string, string>)['X-KB-ID']).toBe('7')
})

it('连接提前断开时报错，不会一直停在生成中', async () => {
  respond(sse('message_start', {}) + sse('token', { delta: '半句' }))
  await expect(collect()).rejects.toThrow('连接中断')
})

it('服务端错误事件是正常结束', async () => {
  respond(sse('error', { code: 'x', message: '不可用' }))
  expect(await collect()).toEqual([{ type: 'error', code: 'x', message: '不可用' }])
})

it('显示后端错误文案而不是原始 JSON', async () => {
  respond(JSON.stringify({ code: 'rate_limited', message: '请求过于频繁' }), {
    status: 429,
    headers: { 'content-type': 'application/json' },
  })
  await expect(collect()).rejects.toThrow(/^请求过于频繁$/)
})

it('停止后立即返回，已停止的请求不会发出', async () => {
  const ctrl = new AbortController()
  const fetchMock = respond(
    new ReadableStream({
      start: (controller) => controller.enqueue(encode(sse('token', { delta: '甲' }))),
    }),
  )
  const pending = collect(ctrl.signal)
  await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled())
  ctrl.abort()
  await pending
  await collect(ctrl.signal)
  expect(fetchMock).toHaveBeenCalledTimes(1)
})
