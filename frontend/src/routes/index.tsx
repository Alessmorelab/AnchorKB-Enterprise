import {
  KnowledgePage,
  GraphPage,
  BenchmarkPage,
  HomePage,
  DocumentsPage,
  DocumentDetailPage,
  ChatPage,
  EvaluationListPage,
  EvaluationDetailPage,
  LoginPage,
  UsersPage,
  RolesPage,
  AccountPage,
  UsagePage,
  FeedbackPage,
  AuditPage,
  StatusPage,
} from './pages'
import { createBrowserRouter } from 'react-router-dom'
import { BasicLayout } from '@/layouts/BasicLayout'
import { RequireAuth } from '@/components/RequireAuth'
import { ErrorPage } from '@/pages/ErrorPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { RequireAdmin } from '@/components/RequireAdmin'

export const router = createBrowserRouter([
  // /login 单独路由，不进 BasicLayout / RequireAuth
  { path: '/login', element: <LoginPage />, errorElement: <ErrorPage /> },
  {
    path: '/',
    element: <RequireAuth />,
    errorElement: <ErrorPage />,
    children: [
      {
        element: <BasicLayout />,
        children: [
          { index: true, element: <HomePage /> },
          { path: 'documents', element: <DocumentsPage /> },
          { path: 'documents/:id', element: <DocumentDetailPage /> },
          { path: 'graph', element: <GraphPage /> },
          { path: 'knowledge', element: <KnowledgePage /> },
          { path: 'chat', element: <ChatPage /> },
          { path: 'account', element: <AccountPage /> },
          // admin only
          {
            element: <RequireAdmin />,
            children: [
              { path: 'benchmark', element: <BenchmarkPage /> },
              { path: 'evaluation', element: <EvaluationListPage /> },
              { path: 'evaluation/runs/:id', element: <EvaluationDetailPage /> },
              { path: 'users', element: <UsersPage /> },
              { path: 'roles', element: <RolesPage /> },
              { path: 'usage', element: <UsagePage /> },
              { path: 'feedback', element: <FeedbackPage /> },
              { path: 'audit', element: <AuditPage /> },
              { path: 'status', element: <StatusPage /> },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])
