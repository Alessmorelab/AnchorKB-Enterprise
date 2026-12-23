import { useCallback, useEffect, useRef, useState } from 'react'

const NEAR_BOTTOM_PX = 80

/** 仅当用户停留在底部时跟随新内容。向上翻看时不打断，直到用户主动回到底部。 */
export function useStickToBottom(content: unknown) {
  const ref = useRef<HTMLDivElement>(null)
  const following = useRef(true)
  const [atBottom, setAtBottom] = useState(true)

  const onScroll = useCallback(() => {
    const el = ref.current
    if (!el) return
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX
    following.current = near
    setAtBottom(near)
  }, [])

  const scrollToBottom = useCallback(() => {
    following.current = true
    setAtBottom(true)
    const el = ref.current
    if (el) el.scrollTop = el.scrollHeight
  }, [])

  useEffect(() => {
    const el = ref.current
    if (el && following.current) el.scrollTop = el.scrollHeight
  }, [content])

  return { ref, onScroll, atBottom, scrollToBottom }
}
