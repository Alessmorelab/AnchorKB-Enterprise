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
export const NewPasswordPage = lazy(() =>
  import('@/pages/NewPasswordPage').then((m) => ({ default: m.NewPasswordPage })),
)
export const AccountPage = lazy(() =>
  import('@/pages/AccountPage').then((m) => ({ default: m.AccountPage })),
)
export const UsagePage = lazy(() =>
  import('@/pages/UsagePage').then((m) => ({ default: m.UsagePage })),
)
export const FeedbackPage = lazy(() =>
  import('@/pages/FeedbackPage').then((m) => ({ default: m.FeedbackPage })),
)
export const AuditPage = lazy(() =>
  import('@/pages/AuditPage').then((m) => ({ default: m.AuditPage })),
)
export const StatusPage = lazy(() =>
  import('@/pages/StatusPage').then((m) => ({ default: m.StatusPage })),
)
