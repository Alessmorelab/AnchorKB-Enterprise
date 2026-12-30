import {
  cleanup,
  fireEvent,
  render as renderPlain,
  screen,
  waitFor,
} from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { App } from 'antd'
import { afterEach, expect, it, vi } from 'vitest'
import * as sdk from '@/client/sdk.gen'
import type { CitationRead } from '@/client/types.gen'
import { useAnchors } from '@/chat/anchors'
import type { UiMessage } from '@/chat/messages'
import { AssistantCard } from './AssistantCard'

const message: UiMessage = {
  id: 'm',
  role: 'assistant',
  content: '',
  citations: [{ ordinal: 1, document_name: 'a.md' } as CitationRead],
  status: 'streaming',
}
afterEach(() => {
  cleanup()
  useAnchors.getState().reset()
})

function render(ui: React.ReactElement) {
  const client = new QueryClient()
  return renderPlain(ui, {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>
        <App>{children}</App>
      </QueryClientProvider>
    ),
  })
}

it('草稿有明确标识，正式回答没有', () => {
  const view = render(
    <AssistantCard message={{ ...message, draft: '草稿内容[1]' }} />,
  )
  expect(screen.getByRole('status').textContent).toContain('正在逐句核验')
  view.rerender(
    <AssistantCard
      message={{ ...message, content: '正式内容[1]', status: 'done' }}
    />,
  )
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.queryByText(/草稿内容/)).toBeNull()
})

it('点击引用后固定到对应的出处，悬停只是临时查看', () => {
  const onOpen = vi.fn()
  render(
    <AssistantCard message={{ ...message, content: '内容[1]' }} onOpenSources={onOpen} />,
  )
  screen.getByRole('button', { name: '引用 1' }).click()
  expect(onOpen).toHaveBeenCalledOnce()
  expect(useAnchors.getState().pinned).toMatchObject({ messageId: 'm', ordinal: 1 })
  fireEvent.mouseEnter(screen.getByText('内容'))
  expect(useAnchors.getState().hover?.ordinals).toEqual([1])
  fireEvent.mouseLeave(screen.getByText('内容'))
  expect(useAnchors.getState().hover).toBeNull()
})

it('停止或出错后可以重新提问', () => {
  const onRetry = vi.fn()
  const view = render(
    <AssistantCard
      message={{ ...message, status: 'stopped' }}
      onRetry={onRetry}
    />,
  )
  expect(screen.getByText(/没有保存回答/)).toBeTruthy()
  screen.getByRole('button', { name: /重新提问/ }).click()
  expect(onRetry).toHaveBeenCalledOnce()
  view.rerender(
    <AssistantCard
      message={{ ...message, content: 'x', status: 'done' }}
      onRetry={onRetry}
    />,
  )
  expect(screen.queryByRole('button', { name: /重新提问/ })).toBeNull()
})

it('工具失败的步骤标为未成功', () => {
  const step = { round: 1, action: 'tool_call', tool: 'hybrid_search', status: 'error' }
  render(
    <AssistantCard
      message={{ ...message, agentSteps: [{ ...step, new_chunks: 0 } as never] }}
    />,
  )
  expect(screen.getAllByText(/混合检索 · 未成功/).length).toBeGreaterThan(0)
  expect(screen.queryByText(/新证据/)).toBeNull()
})

it('“有帮助”可以撤回，提交失败时恢复原状', async () => {
  const submit = vi.spyOn(sdk, 'submitFeedback').mockResolvedValue({} as never)
  render(
    <AssistantCard
      conversationId="c"
      message={{ ...message, content: 'x', status: 'done', saved: true }}
    />,
  )
  const up = screen.getByRole('button', { name: '有帮助' }) as HTMLButtonElement
  const pressed = () => up.getAttribute('aria-pressed')

  up.click()
  await waitFor(() => expect(pressed()).toBe('true'))
  await waitFor(() => expect(up.disabled).toBe(false))
  up.click()
  await waitFor(() => expect(pressed()).toBe('false'))
  expect(submit.mock.calls.map(([o]) => o.body.rating)).toEqual(['up', null])

  await waitFor(() => expect(up.disabled).toBe(false))
  submit.mockRejectedValueOnce(new Error('offline'))
  up.click()
  await waitFor(() => expect(submit).toHaveBeenCalledTimes(3))
  await waitFor(() => expect(pressed()).toBe('false'))
})

it('没有保存的回答不能评价', () => {
  render(
    <AssistantCard
      conversationId="c"
      message={{ ...message, content: 'x', status: 'done' }}
    />,
  )
  expect(screen.queryByRole('button', { name: '有帮助' })).toBeNull()
})
