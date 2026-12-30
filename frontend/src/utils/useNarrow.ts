import { useSyncExternalStore } from 'react'

const query = '(max-width: 860px)'

/** 是否为手机宽度，与样式里的断点一致。 */
export function useNarrow(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const media = window.matchMedia(query)
      media.addEventListener('change', notify)
      return () => media.removeEventListener('change', notify)
    },
    () => window.matchMedia(query).matches,
  )
}
