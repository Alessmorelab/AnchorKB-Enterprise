import { cleanup, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { BasicLayout } from './BasicLayout'

const library = { id: 1, name: '测试库', role: 'reader', archived: false }

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function open(fetcher: () => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(fetcher))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter([
    { path: '/', element: <BasicLayout />, children: [{ index: true, element: <p>页面内容</p> }] },
  ])
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return client
}

const down = () => Promise.resolve(new Response('', { status: 502 }))

it('打开时就连不上，整页提示', async () => {
  open(down)
  expect(await screen.findByText('暂时连不上服务')).toBeTruthy()
  expect(screen.queryByText('页面内容')).toBeNull()
})

it('用到一半断线，页面保持原样，只在顶部提醒', async () => {
  const client = open(() => Promise.resolve(Response.json([library])))
  expect(await screen.findByText('页面内容')).toBeTruthy()
  vi.stubGlobal('fetch', vi.fn(down))
  await client.refetchQueries({ queryKey: ['libraries'] })
  expect(await screen.findByText(/连接中断/)).toBeTruthy()
  expect(screen.getByText('页面内容')).toBeTruthy()
})
