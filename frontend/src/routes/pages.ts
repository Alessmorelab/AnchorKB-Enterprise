import { lazy } from 'react'
export const KnowledgePage = lazy(() =>
  import('@/pages/KnowledgePage').then((m) => ({ default: m.KnowledgePage })),
)
export const GraphPage = lazy(() => import('@/pages/GraphPage').then((m) => ({ default: m.GraphPage })))
export const BenchmarkPage = lazy(() =>
  import('@/pages/BenchmarkPage').then((m) => ({ default: m.BenchmarkPage })),
)
export const HomePage = lazy(() => import('@/pages/HomePage').then((m) => ({ default: m.HomePage })))
export const DocumentsPage = lazy(() =>
  import('@/pages/DocumentsPage').then((m) => ({ default: m.DocumentsPage })),
)
export const DocumentDetailPage = lazy(() =>
  import('@/pages/DocumentDetailPage').then((m) => ({ default: m.DocumentDetailPage })),
)
export const ChatPage = lazy(() => import('@/pages/ChatPage').then((m) => ({ default: m.ChatPage })))
export const EvaluationListPage = lazy(() =>
  import('@/pages/EvaluationListPage').then((m) => ({ default: m.EvaluationListPage })),
)
export const EvaluationDetailPage = lazy(() =>
  import('@/pages/EvaluationDetailPage').then((m) => ({ default: m.EvaluationDetailPage })),
)
export const LoginPage = lazy(() => import('@/pages/LoginPage').then((m) => ({ default: m.LoginPage })))
export const UsersPage = lazy(() => import('@/pages/UsersPage').then((m) => ({ default: m.UsersPage })))
export const RolesPage = lazy(() => import('@/pages/RolesPage').then((m) => ({ default: m.RolesPage })))
