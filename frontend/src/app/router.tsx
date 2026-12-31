import { createBrowserRouter, type RouteObject } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { UsersPage } from '../features/admin/UsersPage'
import { ApprovalsPage } from '../features/approvals/ApprovalsPage'
import { AskPage } from '../features/ask/AskPage'
import { AuditPage } from '../features/audit/AuditPage'
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage'
import { LoginPage } from '../features/auth/LoginPage'
import { ResetPasswordPage } from '../features/auth/ResetPasswordPage'
import { SignUpPage } from '../features/auth/SignUpPage'
import { HistoryDetailPage } from '../features/history/HistoryDetailPage'
import { HistoryPage } from '../features/history/HistoryPage'
import { SchemaPage } from '../features/schema/SchemaPage'
import { SettingsPage } from '../features/settings/SettingsPage'
import { NAV_ITEMS } from '../lib/access'
import { ContactPage } from '../pages/ContactPage'
import { HowItWorksPage } from '../pages/HowItWorksPage'
import { NotFoundPage } from '../pages/NotFoundPage'
import { PrivacyPage } from '../pages/PrivacyPage'
import { TermsPage } from '../pages/TermsPage'
import { RequireAuth } from './RequireAuth'
import { HomeRedirect } from './HomeRedirect'

const screens: Record<string, RouteObject[]> = {
  '/ask': [{ index: true, element: <AskPage /> }],
  '/schema': [{ index: true, element: <SchemaPage /> }],
  '/history': [
    { index: true, element: <HistoryPage /> },
    { path: ':runId', element: <HistoryDetailPage /> },
  ],
  '/admin/users': [{ index: true, element: <UsersPage /> }],
  '/audit': [{ index: true, element: <AuditPage /> }],
  '/approvals': [{ index: true, element: <ApprovalsPage /> }],
}

// One guarded route per nav item, so navigation and routing share the same role rules.
const protectedRoutes: RouteObject[] = NAV_ITEMS.map((item) => ({
  path: item.to,
  element: <RequireAuth roles={item.roles} />,
  children: screens[item.to],
}))

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: '/', element: <HomeRedirect /> },
      { path: 'login', element: <LoginPage /> },
      { path: 'signup', element: <SignUpPage /> },
      { path: 'forgot-password', element: <ForgotPasswordPage /> },
      { path: 'reset-password', element: <ResetPasswordPage /> },
      { path: 'how-it-works', element: <HowItWorksPage /> },
      { path: 'terms', element: <TermsPage /> },
      { path: 'privacy', element: <PrivacyPage /> },
      { path: 'contact', element: <ContactPage /> },
      ...protectedRoutes,
      // Open to every signed-in role. It is not a nav item; the account menus link to it.
      {
        path: 'settings',
        element: <RequireAuth />,
        children: [{ index: true, element: <SettingsPage /> }],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
