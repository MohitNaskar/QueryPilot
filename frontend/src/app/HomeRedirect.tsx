import { Navigate } from 'react-router-dom'
import { homePath } from '../lib/access'
import { useAuth } from './useAuth'

/** "/" sends each person to their own starting screen, or to sign in. */
export function HomeRedirect() {
  const { status, user } = useAuth()
  if (status === 'loading') {
    return (
      <p role="status" className="mx-auto w-full max-w-3xl px-4 py-10 text-ink-soft lg:px-6">
        Checking your session…
      </p>
    )
  }
  return <Navigate to={user ? homePath(user.role) : '/login'} replace />
}
