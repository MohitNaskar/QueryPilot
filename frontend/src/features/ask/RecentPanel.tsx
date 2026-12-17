import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useAsyncData } from '../../hooks/useAsyncData'
import { queryService } from '../../services'

interface RecentPanelProps {
  /** Changes whenever the thread changes, so the list refreshes. */
  refreshKey: string
  onNavigate?: () => void
}

/** Sits on the light sage tint, so hover uses the raised surface to stay visible. */
export function RecentPanel({ refreshKey, onNavigate }: RecentPanelProps) {
  const load = useCallback(() => {
    void refreshKey
    return queryService.listHistory()
  }, [refreshKey])
  const { state } = useAsyncData(load)

  return (
    <div className="p-4">
      <h2 className="text-lg font-semibold">Recent questions</h2>
      {state.status === 'loading' && (
        <p role="status" className="mt-2 text-ink-soft">
          Loading…
        </p>
      )}
      {state.status === 'error' && (
        <p role="alert" className="mt-2 text-danger">
          Recent questions could not be loaded.
        </p>
      )}
      {state.status === 'ready' && state.data.length === 0 && (
        <p className="mt-2 text-ink-soft">Nothing yet. Your questions will appear here.</p>
      )}
      {state.status === 'ready' && state.data.length > 0 && (
        <ul className="mt-2 divide-y divide-sage">
          {state.data.slice(0, 8).map((run) => (
            <li key={run.id}>
              <Link
                to={`/history/${run.id}`}
                onClick={onNavigate}
                className="block rounded-md px-2 py-2.5 hover:bg-raised"
              >
                <span className="line-clamp-2">{run.question}</span>
                <span className="mt-1 block">
                  <StatusBadge status={run.status} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Link
        to="/history"
        onClick={onNavigate}
        className="mt-2 inline-flex min-h-11 items-center underline underline-offset-4"
      >
        View all history
      </Link>
    </div>
  )
}
