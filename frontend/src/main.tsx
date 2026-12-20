import { StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntdApp, ConfigProvider, theme } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from 'react-router-dom'
import { router } from '@/routes'
import 'antd/dist/reset.css'
import '@/styles/observatory.css'
import '@/api/client'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'

useAuthStore.getState().hydrate()

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
})

useAuthStore.subscribe((state, previous) => {
  if (state.user?.id !== previous.user?.id) queryClient.clear()
})

export function RootApp() {
  const dark = useThemeStore((s) => s.dark)
  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          colorPrimary: '#3b82f6',
          colorSuccess: '#10b981',
          colorWarning: '#f59e0b',
          colorError: '#ef4444',
          colorBgBase: dark ? '#0b1018' : '#f4f7fb',
          colorBgContainer: dark ? '#131b29' : '#ffffff',
          colorBgElevated: dark ? '#162032' : '#ffffff',
          colorBorder: dark ? '#1f2b3e' : '#e2e8f0',
          colorBorderSecondary: dark ? '#1b2638' : '#edf2f7',
          borderRadius: 10,
        },
      }}
    >
      <AntdApp>
        <QueryClientProvider client={queryClient}>
          <Suspense fallback={<div style={{ padding: 32 }}>加载中…</div>}>
            <RouterProvider router={router} />
          </Suspense>
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('root element not found')

createRoot(root).render(
  <StrictMode>
    <RootApp />
  </StrictMode>,
)
