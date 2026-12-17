import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { SelectField } from '../../components/ui/SelectField'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { TextField } from '../../components/ui/TextField'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { usePreferences } from '../../app/usePreferences'
import { RUN_STATUS, STATUS_FILTER_OPTIONS } from '../../lib/runStatus'
import { queryService } from '../../services'
import type { RunStatus } from '../../services/types'

export function HistoryPage() {
  usePageTitle('History')
  const { formatDateTime } = usePreferences()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<RunStatus | 'all'>('all')
  const load = useCallback(() => queryService.listHistory({ search, status }), [search, status])
  const { state, reload } = useAsyncData(load)
  const filtered = search.trim() !== '' || status !== 'all'

  return (
    <Page>
      <PageHeader
        title="History"
        description="Past questions and what happened to them. Open one to see the full answer, SQL and query trail."
      />

      <div className="mb-6 grid gap-4 sm:grid-cols-[minmax(0,1fr)_16rem]">
        <TextField
          id="history-search"
          label="Search questions"
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <SelectField
          id="history-status"
          label="Status"
          value={status}
          onChange={(event) => setStatus(event.target.value as RunStatus | 'all')}
        >
          <option value="all">All statuses</option>
          {STATUS_FILTER_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {RUN_STATUS[option].label}
            </option>
          ))}
        </SelectField>
      </div>

      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading history…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="History could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}

      {state.status === 'ready' && (
        <>
          <p role="status" className="mb-2 text-sm text-ink-soft">
            {state.data.length} {state.data.length === 1 ? 'question' : 'questions'}
            {filtered ? ' match your filters' : ''}
          </p>
          {state.data.length === 0 ? (
            <div className="border-y border-sage py-8">
              <p className="font-medium">
                {filtered ? 'No questions match these filters.' : 'No questions yet.'}
              </p>
              {filtered ? (
                <Button
                  variant="secondary"
                  className="mt-3"
                  onClick={() => {
                    setSearch('')
                    setStatus('all')
                  }}
                >
                  Clear filters
                </Button>
              ) : (
                <Link
                  to="/ask"
                  className="mt-3 inline-flex min-h-11 items-center underline underline-offset-4"
                >
                  Ask your first question
                </Link>
              )}
            </div>
          ) : (
            <ul className="divide-y divide-sage border-y border-sage">
              {state.data.map((run) => (
                <li key={run.id}>
                  <Link
                    to={`/history/${run.id}`}
                    className="flex flex-col gap-2 py-3 hover:bg-sage-tint sm:flex-row sm:items-center sm:justify-between sm:gap-4 sm:px-2"
                  >
                    <span className="min-w-0">
                      <span className="block font-medium">{run.question}</span>
                      <span className="block text-sm text-ink-soft">
                        {run.askedByName} · {formatDateTime(run.createdAt)}
                        {run.rowCount !== null &&
                          ` · ${run.rowCount} ${run.rowCount === 1 ? 'row' : 'rows'}`}
                      </span>
                    </span>
                    <span className="shrink-0">
                      <StatusBadge status={run.status} />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Page>
  )
}
