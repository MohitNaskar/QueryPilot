import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { ForbiddenPage } from '../pages/ForbiddenPage'
import type { Role } from '../services/types'
import { useAuth } from './useAuth'

/**
 * Convenience gate for the UI only. It improves navigation; it does not protect data.
 * The backend must authenticate and authorise every request.
 */
export function RequireAuth({ roles }: { roles?: readonly Role[] }) {
  const { status, user, endedReason } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <p role="status" className="mx-auto w-full max-w-3xl px-4 py-10 text-ink-soft lg:px-6">
        Checking your session…
      </p>
    )
  }

  if (!user) {
    // After an explicit sign-out there is no page to return to.
    const from =
      endedReason === 'signed-out'
        ? undefined
        : `${location.pathname}${location.search}${location.hash}`
    return <Navigate to="/login" replace state={{ from }} />
  }

  if (roles && !roles.includes(user.role)) return <ForbiddenPage />

  return <Outlet />
}
