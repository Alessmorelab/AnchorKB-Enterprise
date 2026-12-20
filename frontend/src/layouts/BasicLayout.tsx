import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Button, Result, Spin, Switch, Tooltip } from 'antd'
import {
  ApartmentOutlined,
  BookOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  LineChartOutlined,
  LogoutOutlined,
  MessageOutlined,
  MoonOutlined,
  SafetyOutlined,
  TeamOutlined,
} from '@ant-design/icons'
import { LibraryControl } from '@/components/LibraryControl'
import { switchLibrary, useLibraries } from '@/api/workspace'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'

interface NavItem {
  key: string
  label: string
  icon: React.ReactNode
}

const coreItems: NavItem[] = [
  { key: '/', label: '工作台总览', icon: <DashboardOutlined /> },
  { key: '/chat', label: '智能问答', icon: <MessageOutlined /> },
]

const assetItems: NavItem[] = [
  { key: '/documents', label: '知识库', icon: <DatabaseOutlined /> },
  { key: '/graph', label: '知识图谱', icon: <ApartmentOutlined /> },
  { key: '/knowledge', label: 'Wiki 百科', icon: <BookOutlined /> },
]

const qualityAdminItems: NavItem[] = [
  { key: '/benchmark', label: '消融评测', icon: <LineChartOutlined /> },
  { key: '/evaluation', label: '历史评测', icon: <ExperimentOutlined /> },
  { key: '/users', label: '用户管理', icon: <TeamOutlined /> },
  { key: '/roles', label: '角色管理', icon: <SafetyOutlined /> },
]

function isActive(pathname: string, key: string): boolean {
  if (key === '/') return pathname === '/'
  return pathname === key || pathname.startsWith(key + '/')
}

export function BasicLayout() {
  const location = useLocation()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const logout = useAuthStore((s) => s.logout)
  const isAdmin = Boolean(user?.isAdmin)
  const { dark, setDark } = useThemeStore()

  const { current, query } = useLibraries()
  if (query.isLoading) return <Spin fullscreen />
  if (!current) {
    return (
      <Result
        status="403"
        title="当前知识库不可用"
        extra={<Button onClick={() => switchLibrary(1)}>返回默认库</Button>}
      />
    )
  }

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const renderGroup = (title: string, items: NavItem[]) => (
    <div key={title}>
      <div className="obs-nav-group-label">{title}</div>
      {items.map((item) => (
        <Link
          key={item.key}
          to={item.key}
          className={`obs-nav-link ${isActive(location.pathname, item.key) ? 'active' : ''}`}
        >
          {item.icon}
          <span>{item.label}</span>
        </Link>
      ))}
    </div>
  )

  return (
    <div className="obs-shell">
      <aside className="obs-sider">
        <div className="obs-brand">
          <span className="obs-brand-icon">⚓</span>
          <span>企业级 AI 知识库</span>
        </div>

        <nav className="obs-nav">
          {renderGroup('核心入口', coreItems)}
          {renderGroup('知识资产', assetItems)}
          {isAdmin && renderGroup('质量验证', qualityAdminItems)}
        </nav>

        <div className="obs-sider-footer">
          <div className="obs-theme-row">
            <span>
              <MoonOutlined style={{ marginRight: 6 }} />
              暗黑观测台
            </span>
            <Switch size="small" checked={dark} onChange={setDark} />
          </div>

          <div className="obs-account-card">
            <div className="obs-account-avatar">
              {(user?.displayName || user?.username || 'A').slice(0, 1).toUpperCase()}
            </div>
            <div className="obs-account-info">
              <div className="obs-account-name">
                {user?.displayName || user?.username || '用户'}
              </div>
              <div className="obs-account-sub">
                {isAdmin ? '系统管理员' : '成员'} · {user?.username}
              </div>
            </div>
            <Tooltip title="退出登录">
              <Button
                type="text"
                size="small"
                icon={<LogoutOutlined />}
                onClick={handleLogout}
              />
            </Tooltip>
          </div>
        </div>
      </aside>

      <div className="obs-main">
        <header className="obs-topbar">
          <LibraryControl />
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="obs-pill obs-pill-emerald">
              <i className="obs-dot" /> 单库 PG16 运行中
            </span>
            <span className="obs-pill">
              <DatabaseOutlined /> {query.data?.filter((k) => !k.archived).length ?? 1} 个知识库
            </span>
          </div>
        </header>

        <main className="obs-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
