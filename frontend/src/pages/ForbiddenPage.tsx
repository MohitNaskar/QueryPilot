import { Link } from 'react-router-dom'
import { useAuth } from '../app/useAuth'
import { RoleBadge } from '../components/ui/RoleBadge'
import { usePageTitle } from '../hooks/usePageTitle'
import { homeLabel, homePath } from '../lib/access'

export function ForbiddenPage() {
  const { user } = useAuth()
  usePageTitle('No access')
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10 lg:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">You do not have access to this page</h1>
      <p className="mt-3 text-ink-soft">
        This screen is not part of your role. Ask an administrator if you need it.
      </p>
      {user && (
        <p className="mt-3 flex items-center gap-2">
          Your role: <RoleBadge role={user.role} />
        </p>
      )}
      <Link
        to={user ? homePath(user.role) : '/login'}
        className="mt-4 inline-flex min-h-11 items-center underline underline-offset-4"
      >
        {user ? homeLabel(user.role) : 'Go to sign in'}
      </Link>
    </div>
  )
}
