import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it } from 'vitest'
import { useStickToBottom } from './useStickToBottom'

let height = 1000

function Stream({ text }: { text: string }) {
  const { ref, onScroll, atBottom, scrollToBottom } = useStickToBottom(text)
  return (
    <>
      <div ref={ref} onScroll={onScroll} data-testid="stream">
        {text}
      </div>
      {!atBottom && <button onClick={scrollToBottom}>回到底部</button>}
    </>
  )
}

beforeEach(() => {
  height = 1000
  Object.defineProperty(HTMLElement.prototype, 'scrollHeight', {
    configurable: true,
    get: () => height,
  })
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', {
    configurable: true,
    get: () => 400,
  })
})
afterEach(cleanup)

it('在底部时跟随，向上翻看时不打断', () => {
  const view = render(<Stream text="一" />)
  const el = screen.getByTestId('stream')
  expect(el.scrollTop).toBe(1000)

  el.scrollTop = 100
  fireEvent.scroll(el)
  height = 1500
  view.rerender(<Stream text="一二" />)
  expect(el.scrollTop).toBe(100)

  act(() => screen.getByText('回到底部').click())
  expect(el.scrollTop).toBe(1500)
  height = 1800
  view.rerender(<Stream text="一二三" />)
  expect(el.scrollTop).toBe(1800)
  expect(screen.queryByText('回到底部')).toBeNull()
})
