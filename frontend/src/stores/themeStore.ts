import { create } from 'zustand'

const STORAGE_KEY = 'rag.ui.theme'

interface ThemeState {
  dark: boolean
  setDark: (dark: boolean) => void
  toggle: () => void
}

function loadInitial(): boolean {
  const saved = localStorage.getItem(STORAGE_KEY)
  if (saved === 'light') return false
  return true
}

export const useThemeStore = create<ThemeState>((set) => ({
  dark: loadInitial(),
  setDark: (dark) => {
    localStorage.setItem(STORAGE_KEY, dark ? 'dark' : 'light')
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    set({ dark })
  },
  toggle: () =>
    set((s) => {
      const next = !s.dark
      localStorage.setItem(STORAGE_KEY, next ? 'dark' : 'light')
      document.documentElement.dataset.theme = next ? 'dark' : 'light'
      return { dark: next }
    }),
}))

document.documentElement.dataset.theme = loadInitial() ? 'dark' : 'light'
