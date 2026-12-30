import { afterEach, expect, it } from 'vitest'
import { activeTarget, citedOrdinals, useAnchors } from './anchors'

afterEach(() => useAnchors.getState().reset())

it('按出现顺序列出用到的编号', () => {
  expect(citedOrdinals('甲[3]。乙[1][3]。')).toEqual([3, 1])
  expect(citedOrdinals('没有引用')).toEqual([])
})

it('悬停优先于点选，离开后回到点选的那一处', () => {
  const { pin, setHover, setMessage } = useAnchors.getState()
  pin({ messageId: 'a', ordinals: [2], ordinal: 2 })
  setHover({ messageId: 'a', ordinals: [1] })
  expect(activeTarget(useAnchors.getState())?.ordinals).toEqual([1])
  setHover(null)
  expect(activeTarget(useAnchors.getState())?.ordinals).toEqual([2])
  // 换到另一条回答后，原来的点选不再有效
  setMessage('b')
  expect(activeTarget(useAnchors.getState())).toBeNull()
})

it('指着另一条回答时，右侧换成那一条的出处，离开后换回来', () => {
  const { pin, setHover } = useAnchors.getState()
  pin({ messageId: 'a', ordinals: [1], ordinal: 1 })
  setHover({ messageId: 'b', ordinals: [1] })
  expect(useAnchors.getState().messageId).toBe('b')
  setHover(null)
  expect(useAnchors.getState().messageId).toBe('a')
  expect(activeTarget(useAnchors.getState())?.messageId).toBe('a')
})
