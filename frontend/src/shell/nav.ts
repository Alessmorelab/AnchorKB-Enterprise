/** 导航条目。命令面板与侧栏共用同一份。 */

import type { ComponentType } from 'react'
import { AdminIcon, ChatIcon, DocsIcon, GraphIcon, HomeIcon, TopicIcon } from '@/components/icons'

export interface NavItem {
  to: string
  label: string
  /** 命令面板里除名称外也能搜到的叫法 */
  words?: string
}

export const MAIN_NAV: (NavItem & { icon: ComponentType })[] = [
  { to: '/', label: '首页', icon: HomeIcon },
  { to: '/chat', label: '问答', icon: ChatIcon, words: '提问 对话 聊天' },
  { to: '/documents', label: '文档', icon: DocsIcon, words: '资料 文件 上传' },
  { to: '/knowledge', label: '词条', icon: TopicIcon, words: '知识 冲突 审核 wiki' },
  { to: '/graph', label: '图谱', icon: GraphIcon, words: '知识图谱 关系' },
]

export const AdminNavIcon = AdminIcon

export const ADMIN_NAV: { title: string; items: NavItem[] }[] = [
  {
    title: '运营',
    items: [
      { to: '/usage', label: '用量', words: '费用 统计 token' },
      { to: '/feedback', label: '回答反馈', words: '评价 差评' },
      { to: '/benchmark', label: '策略评测', words: '准确率 对比' },
      { to: '/evaluation', label: '历史评测', words: '质量' },
    ],
  },
  {
    title: '系统',
    items: [
      { to: '/users', label: '用户', words: '账号 成员' },
      { to: '/roles', label: '角色', words: '权限 标签' },
      { to: '/audit', label: '操作日志', words: '审计' },
      { to: '/status', label: '系统状态', words: '健康 检查' },
    ],
  },
]

export const ADMIN_PATHS = ADMIN_NAV.flatMap((group) => group.items.map((item) => item.to))

export function isActive(pathname: string, to: string): boolean {
  if (to === '/') return pathname === '/'
  return pathname === to || pathname.startsWith(`${to}/`)
}
