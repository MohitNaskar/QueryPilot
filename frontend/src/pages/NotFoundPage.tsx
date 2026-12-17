import { Link } from 'react-router-dom'
import { usePageTitle } from '../hooks/usePageTitle'

export function NotFoundPage() {
  usePageTitle('Page not found')
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10 lg:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-3 text-ink-soft">That address does not match a QueryPilot page.</p>
      <Link to="/" className="mt-4 inline-flex min-h-11 items-center underline underline-offset-4">
        Go to the home page
      </Link>
    </div>
  )
}
