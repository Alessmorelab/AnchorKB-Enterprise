/** 回答中的一句话与它的出处之间的对应关系。悬停、聚焦和点选共用，锚线据此绘制。 */

import { create } from 'zustand'

export interface AnchorTarget {
  messageId: string
  ordinals: number[]
  /** 从哪一句出发。由出处反查时为空，表示所有引用了它的句子 */
  claim?: string
  /** 那句话的文字，用来在原文里找到对应的一行 */
  text?: string
}

interface AnchorState {
  /** 右侧显示哪条回答的出处 */
  messageId: string | null
  hover: AnchorTarget | null
  /** 点选后保持，直到再次点击或换到别处 */
  pinned: (AnchorTarget & { ordinal: number }) | null
  setMessage: (id: string | null) => void
  setHover: (target: AnchorTarget | null) => void
  pin: (target: (AnchorTarget & { ordinal: number }) | null) => void
  reset: () => void
}

export const useAnchors = create<AnchorState>((set) => ({
  messageId: null,
  hover: null,
  pinned: null,
  setMessage: (messageId) =>
    set((s) =>
      s.messageId === messageId
        ? s
        : { messageId, hover: null, pinned: s.pinned?.messageId === messageId ? s.pinned : null },
    ),
  // 右侧随之换成所指回答的出处，否则编号相同时会指到另一条回答的原文上
  setHover: (hover) =>
    set((s) => ({
      hover,
      messageId: hover?.messageId ?? s.pinned?.messageId ?? s.messageId,
    })),
  pin: (pinned) =>
    set((s) => ({ pinned, hover: null, messageId: pinned?.messageId ?? s.messageId })),
  reset: () => set({ messageId: null, hover: null, pinned: null }),
}))

export const activeTarget = (s: Pick<AnchorState, 'hover' | 'pinned'>) => s.hover ?? s.pinned

/** 引用了某个编号的各段话，拼在一起 */
export function claimsCiting(content: string, ordinal: number): string {
  return content
    .split(/\n+/)
    .filter((line) => line.includes(`[${ordinal}]`))
    .join('\n')
    .replace(/\[\d+\]/g, '')
}

/** 回答正文里实际用到的编号，按出现顺序。 */
export function citedOrdinals(content: string): number[] {
  return [...new Set([...content.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])))]
}
