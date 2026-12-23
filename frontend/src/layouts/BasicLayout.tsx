import { Suspense, useEffect, useRef } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { Button, Result, Spin, Tooltip } from 'antd'
import {
  ApartmentOutlined,
  AuditOutlined,
  BarChartOutlined,
  BookOutlined,
  CloudServerOutlined,
  ExperimentOutlined,
  FileTextOutlined,
  HistoryOutlined,
  HomeOutlined,
  LikeOutlined,
  LogoutOutlined,
  MessageOutlined,
  SafetyOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import { useQuery } from '@tanstack/react-query'
import { BrandMark } from '@/components/BrandMark'
import { LibraryControl } from '@/components/LibraryControl'
import { feedbackKey } from '@/api/queryKeys'
import { switchLibrary, useLibraries } from '@/api/workspace'
import { listFeedback } from '@/client/sdk.gen'
import { useAuthStore } from '@/stores/authStore'

interface NavItem {
  key: string
  label: string
  icon: React.ReactNode
  badge?: number
}

const coreItems: NavItem[] = [
  { key: '/', label: '首页', icon: <HomeOutlined /> },
  { key: '/chat', label: '问答', icon: <MessageOutlined /> },
]

const assetItems: NavItem[] = [
  { key: '/documents', label: '文档', icon: <FileTextOutlined /> },
  { key: '/knowledge', label: '词条', icon: <BookOutlined /> },
  { key: '/graph', label: '知识图谱', icon: <ApartmentOutlined /> },
]

const adminItems: NavItem[] = [
  { key: '/users', label: '用户', icon: <TeamOutlined /> },
  { key: '/roles', label: '角色', icon: <SafetyOutlined /> },
  { key: '/audit', label: '操作日志', icon: <AuditOutlined /> },
  { key: '/status', label: '系统状态', icon: <CloudServerOutlined /> },
]

function isActive(pathname: string, key: string): boolean {
  if (key === '/') return pathname === '/'
  return pathname === key || pathname.startsWith(key + '/')
}

export function BasicLayout() {
  const location = useLocation()
  const user = useAuthStore((s) => s.user)
  const logout = useAuthStore((s) => s.logout)
  const isAdmin = Boolean(user?.isAdmin)
  const { current, query } = useLibraries()

  // 窄屏的导航横向滚动，让当前页始终可见
  const navRef = useRef<HTMLElement>(null)
  useEffect(() => {
    navRef.current
      ?.querySelector('[aria-current]')
      ?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [location.pathname, current])

  const openFeedback = useQuery({
    queryKey: [...feedbackKey, 'open-count'],
    queryFn: async () =>
      (await listFeedback({ query: { rating: 'down', resolved: false, page_size: 1 } })).data!
        .total,
    enabled: isAdmin && Boolean(current),
    refetchInterval: 60_000,
  })

  if (query.isLoading) return <Spin fullscreen />
  if (query.isError) {
    return (
      <Result
        status="warning"
        title="暂时连不上服务"
        subTitle={(query.error as Error).message}
        extra={<Button onClick={() => query.refetch()}>重试</Button>}
      />
    )
  }
  if (!current) {
    return (
      <Result
        status="403"
        title="当前知识库不可用"
        subTitle="它可能已被归档，或你不再是成员。"
        extra={<Button onClick={() => switchLibrary(1)}>返回默认库</Button>}
      />
    )
  }

  const qualityItems: NavItem[] = [
    { key: '/usage', label: '用量', icon: <BarChartOutlined /> },
    { key: '/feedback', label: '回答反馈', icon: <LikeOutlined />, badge: openFeedback.data },
    { key: '/benchmark', label: '策略评测', icon: <ExperimentOutlined /> },
    { key: '/evaluation', label: '历史评测', icon: <HistoryOutlined /> },
  ]

  const handleLogout = () => {
    logout()
    // 整页跳转：清空内存中的数据，也不把当前页面留给下一个登录者
    window.location.assign('/login')
  }

  const renderGroup = (title: string | null, items: NavItem[]) => (
    <div key={title ?? 'core'} className="obs-nav-group">
      {title && <div className="obs-nav-group-label">{title}</div>}
      {items.map((item) => {
        const active = isActive(location.pathname, item.key)
        return (
          <Link
            key={item.key}
            to={item.key}
            aria-current={active ? 'page' : undefined}
            className={`obs-nav-link ${active ? 'active' : ''}`}
          >
            <span aria-hidden="true">{item.icon}</span>
            <span>{item.label}</span>
            {item.badge ? (
              <span className="obs-nav-badge" aria-label={`${item.badge} 条待处理`}>
                {item.badge > 99 ? '99+' : item.badge}
              </span>
            ) : null}
          </Link>
        )
      })}
    </div>
  )

  const name = user?.displayName || user?.username || '用户'

  return (
    <div className="obs-shell">
      <aside className="obs-sider">
        <Link to="/" className="obs-brand">
          <BrandMark size={26} />
          <span>AnchorKB</span>
        </Link>
        <LibraryControl />

        <nav ref={navRef} className="obs-nav" aria-label="主导航">
          {renderGroup(null, coreItems)}
          {renderGroup('知识', assetItems)}
          {isAdmin && renderGroup('运营', qualityItems)}
          {isAdmin && renderGroup('管理', adminItems)}
        </nav>

        <div className="obs-account">
          <Link to="/account" className="obs-account-info" aria-label={`${name}，账号设置`}>
            <span className="obs-avatar">{name.slice(0, 1).toUpperCase()}</span>
            <div style={{ minWidth: 0 }}>
              <div className="obs-account-name">{name}</div>
              <div className="obs-account-sub">{isAdmin ? '系统管理员' : '账号设置'}</div>
            </div>
          </Link>
          <Tooltip title="退出登录">
            <Button
              type="text"
              aria-label="退出登录"
              icon={<LogoutOutlined />}
              onClick={handleLogout}
            />
          </Tooltip>
        </div>
      </aside>

      <main className="obs-content">
        <Suspense fallback={<Spin style={{ display: 'block', paddingTop: 80 }} />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  )
}
