import { create } from 'zustand'

export type ThemeMode = 'system' | 'light' | 'dark'

const STORAGE_KEY = 'rag.ui.theme'
const systemDark = window.matchMedia?.('(prefers-color-scheme: dark)')

interface ThemeState {
  mode: ThemeMode
  dark: boolean
  setMode: (mode: ThemeMode) => void
}

function resolve(mode: ThemeMode): boolean {
  const dark = mode === 'system' ? (systemDark?.matches ?? false) : mode === 'dark'
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  return dark
}

const saved = localStorage.getItem(STORAGE_KEY)
const initial: ThemeMode = saved === 'dark' || saved === 'light' ? saved : 'system'

export const useThemeStore = create<ThemeState>((set) => ({
  mode: initial,
  dark: resolve(initial),
  setMode: (mode) => {
    if (mode === 'system') localStorage.removeItem(STORAGE_KEY)
    else localStorage.setItem(STORAGE_KEY, mode)
    set({ mode, dark: resolve(mode) })
  },
}))

systemDark?.addEventListener?.('change', () => {
  const { mode, setMode } = useThemeStore.getState()
  if (mode === 'system') setMode(mode)
})
