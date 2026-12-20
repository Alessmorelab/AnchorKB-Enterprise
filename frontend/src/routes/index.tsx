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
} from './pages'
import { createBrowserRouter } from 'react-router-dom'
import { BasicLayout } from '@/layouts/BasicLayout'
import { RequireAuth } from '@/components/RequireAuth'
import { RequireAdmin } from '@/components/RequireAdmin'

export const router = createBrowserRouter([
  // /login 单独路由，不进 BasicLayout / RequireAuth
  { path: '/login', element: <LoginPage /> },
  {
    path: '/',
    element: <RequireAuth />,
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
          // admin only
          {
            element: <RequireAdmin />,
            children: [
              { path: 'benchmark', element: <BenchmarkPage /> },
              { path: 'evaluation', element: <EvaluationListPage /> },
              { path: 'evaluation/runs/:id', element: <EvaluationDetailPage /> },
              { path: 'users', element: <UsersPage /> },
              { path: 'roles', element: <RolesPage /> },
            ],
          },
        ],
      },
    ],
  },
])
