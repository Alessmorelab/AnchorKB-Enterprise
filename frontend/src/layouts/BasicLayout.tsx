import { Suspense, useEffect, useRef } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { Button, Spin, Tooltip } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { feedbackKey } from '@/api/queryKeys'
import { switchLibrary, useLibraries } from '@/api/workspace'
import { listFeedback } from '@/client/sdk.gen'
import { BrandMark } from '@/components/BrandMark'
import { LogoutIcon, MoonIcon, SearchIcon, SunIcon } from '@/components/icons'
import { LibraryControl } from '@/components/LibraryControl'
import { Lost } from '@/components/Lost'
import { CommandPalette } from '@/shell/CommandPalette'
import { ADMIN_NAV, ADMIN_PATHS, AdminNavIcon, isActive, MAIN_NAV } from '@/shell/nav'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { useUiStore } from '@/stores/uiStore'

const MOD = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl '

export function BasicLayout() {
  const { pathname } = useLocation()
  const { current, query } = useLibraries()

  if (query.isLoading) return <Spin fullscreen />
  // 已经打开的页面遇到短暂断线时保持原样，否则写到一半的问题和正在生成的回答都会丢
  if (query.isError && !query.data) {
    return (
      <Lost
        title="暂时连不上服务"
        action={
          <Button loading={query.isFetching} onClick={() => query.refetch()}>
            立即重试
          </Button>
        }
      >
        正在自动重试，服务恢复后会直接打开。
      </Lost>
    )
  }
  if (!current) {
    return (
      <Lost
        title="当前知识库不可用"
        action={
          <Button type="primary" onClick={() => switchLibrary(1)}>
            返回默认库
          </Button>
        }
      >
        它可能已被归档，或你不再是成员。
      </Lost>
    )
  }

  const inAdmin = ADMIN_PATHS.some((to) => isActive(pathname, to))
  return (
    <div className="obs-shell">
      <Rail inAdmin={inAdmin} />
      <main className="obs-content">
        {pathname !== '/chat' && <TopStrip />}
        <div className={inAdmin ? 'obs-admin' : 'obs-page'}>
          {inAdmin && <AdminNav />}
          <div className="obs-page-body">
            <Suspense fallback={<Spin style={{ display: 'block', paddingTop: 80 }} />}>
              <Outlet />
            </Suspense>
          </div>
        </div>
      </main>
      <CommandPalette />
      {query.isError && (
        <div className="obs-offline" role="status">
          连接中断，正在重试。已显示的内容不受影响。
        </div>
      )}
    </div>
  )
}

export function SearchButton() {
  const setPalette = useUiStore((s) => s.setPalette)
  return (
    <button type="button" className="obs-search" onClick={() => setPalette(true)}>
      <SearchIcon size={17} />
      <span>搜索或提问</span>
      <kbd>{MOD}K</kbd>
    </button>
  )
}

function TopStrip() {
  return (
    <div className="obs-strip">
      <LibraryControl />
      <SearchButton />
    </div>
  )
}

function useOpenFeedback() {
  const isAdmin = useAuthStore((s) => Boolean(s.user?.isAdmin))
  const { data } = useQuery({
    queryKey: [...feedbackKey, 'open-count'],
    queryFn: async () =>
      (await listFeedback({ query: { rating: 'down', resolved: false, page_size: 1 } })).data!
        .total,
    enabled: isAdmin,
    refetchInterval: 60_000,
  })
  return data ?? 0
}

const capped = (n: number) => (n > 99 ? '99+' : n)

function Rail({ inAdmin }: { inAdmin: boolean }) {
  const { pathname } = useLocation()
  const { user, logout } = useAuthStore()
  const { dark, setMode } = useThemeStore()
  const feedback = useOpenFeedback()
  const isAdmin = Boolean(user?.isAdmin)
  const name = user?.displayName || user?.username || '用户'

  const handleLogout = () => {
    logout()
    // 整页跳转：清空内存中的数据，也不把当前页面留给下一个登录者
    window.location.assign('/login')
  }

  return (
    <aside className="obs-rail">
      <Link to="/" className="obs-brand" aria-label="AnchorKB 首页" viewTransition>
        <BrandMark size={34} />
      </Link>
      <nav className="obs-rail-nav" aria-label="主导航">
        {MAIN_NAV.map(({ to, label, icon: Glyph }) => (
          <Link
            key={to}
            to={to}
            viewTransition
            className="obs-rail-item"
            aria-current={isActive(pathname, to) ? 'page' : undefined}
          >
            <span>
              <Glyph />
            </span>
            {label}
          </Link>
        ))}
        {isAdmin && (
          <Link
            to={ADMIN_PATHS[0]!}
            viewTransition
            className="obs-rail-item"
            aria-current={inAdmin ? 'page' : undefined}
          >
            <span>
              <AdminNavIcon />
              {feedback > 0 && !inAdmin && (
                <i aria-label={`${feedback} 条反馈待处理`}>{capped(feedback)}</i>
              )}
            </span>
            管理
          </Link>
        )}
      </nav>
      <div className="obs-rail-foot">
        <Tooltip title={dark ? '换成浅色' : '换成深色'} placement="right">
          <button
            type="button"
            className="obs-rail-tool"
            aria-label={dark ? '换成浅色' : '换成深色'}
            onClick={() => setMode(dark ? 'light' : 'dark')}
          >
            {dark ? <SunIcon size={20} /> : <MoonIcon size={20} />}
          </button>
        </Tooltip>
        <Tooltip title="退出登录" placement="right">
          <button
            type="button"
            className="obs-rail-tool"
            aria-label="退出登录"
            onClick={handleLogout}
          >
            <LogoutIcon size={20} />
          </button>
        </Tooltip>
        <Tooltip title={`${name}，账号设置`} placement="right">
          <Link
            to="/account"
            viewTransition
            className="obs-avatar"
            aria-label={`${name}，账号设置`}
            aria-current={pathname === '/account' ? 'page' : undefined}
          >
            {name.slice(0, 1).toUpperCase()}
          </Link>
        </Tooltip>
      </div>
    </aside>
  )
}

function AdminNav() {
  const { pathname } = useLocation()
  const feedback = useOpenFeedback()
  const nav = useRef<HTMLElement>(null)
  // 窄屏横向滚动，让当前页始终可见
  useEffect(() => {
    nav.current
      ?.querySelector('[aria-current]')
      ?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [pathname])

  return (
    <nav className="obs-admin-nav" aria-label="管理" ref={nav}>
      {ADMIN_NAV.map((group) => (
        <div key={group.title}>
          <div className="obs-admin-title">{group.title}</div>
          {group.items.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              viewTransition
              aria-current={isActive(pathname, item.to) ? 'page' : undefined}
            >
              {item.label}
              {item.to === '/feedback' && feedback > 0 && <i>{capped(feedback)}</i>}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  )
}
