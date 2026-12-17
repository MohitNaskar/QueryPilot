import { useCallback, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ClipboardCheck } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { usePreferences } from '../../app/usePreferences'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Modal } from '../../components/ui/Modal'
import { SelectField } from '../../components/ui/SelectField'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { formatDuration } from '../../lib/format'
import { queryService } from '../../services'
import type { AuditEntry } from '../../services/types'
import { TrailDetailList } from '../ask/QueryTrail'
import { SqlBlock } from '../ask/SqlBlock'

type Filter = 'all' | 'query' | 'account'

const HEADERS = ['Time', 'By', 'Subject', 'Action', 'Outcome', 'Rows', 'Details']

export function AuditPage() {
  usePageTitle('Audit log')
  const { user } = useAuth()
  const { formatDateTime } = usePreferences()
  const load = useCallback(() => queryService.listAudit(), [])
  const { state, reload } = useAsyncData(load)
  const [selected, setSelected] = useState<AuditEntry | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const returnFocus = useRef<HTMLElement | null>(null)
  const isAdmin = user?.role === 'admin'

  const entries = useMemo(
    () =>
      state.status === 'ready'
        ? state.data.filter((entry) => filter === 'all' || entry.kind === filter)
        : [],
    [state, filter],
  )

  return (
    <Page>
      <PageHeader
        title="Audit log"
        description={
          isAdmin
            ? 'Query activity and every account action, newest first. Open an entry for the details.'
            : 'Every query action, newest first. Open an entry to see what was checked and what ran.'
        }
      />
      <p className="-mt-3 mb-4 text-sm text-ink-soft">
        <span className="mr-1.5 rounded border border-ink px-1.5 text-xs font-semibold tracking-wide text-ink">
          DEMO
        </span>
        Sample entries from the mock service. The log resets when the page reloads.
      </p>

      {isAdmin && (
        <SelectField
          id="audit-filter"
          label="Show"
          className="mb-4 max-w-xs"
          value={filter}
          onChange={(event) => setFilter(event.target.value as Filter)}
        >
          <option value="all">All activity</option>
          <option value="account">Account changes</option>
          <option value="query">Queries</option>
        </SelectField>
      )}

      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading audit log…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="The audit log could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}

      {state.status === 'ready' && (
        <>
          <p role="status" className="mb-2 text-sm text-ink-soft">
            {entries.length} {entries.length === 1 ? 'entry' : 'entries'}
          </p>
          <div
            role="region"
            aria-label="Audit log table, scrollable"
            tabIndex={0}
            className="relative overflow-x-auto rounded-md border border-ink-soft bg-raised"
          >
            <table className="w-full min-w-[60rem] border-collapse text-left">
              <caption className="sr-only">Audit log entries, newest first</caption>
              <thead className="bg-sage-tint">
                <tr className="border-b-2 border-ink-soft">
                  {HEADERS.map((header) => (
                    <th
                      key={header}
                      scope="col"
                      className={`px-3 py-2 font-semibold ${header === 'Rows' ? 'text-right' : ''}`}
                    >
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-sage">
                {entries.map((entry) => (
                  <tr key={entry.id} className="align-top">
                    <td className="whitespace-nowrap px-3 py-2">{formatDateTime(entry.at)}</td>
                    <td className="whitespace-nowrap px-3 py-2">{entry.userName}</td>
                    <td className="max-w-md px-3 py-2">
                      {entry.kind === 'query' ? (
                        entry.question
                      ) : (
                        <>
                          <span className="font-medium">{entry.target.name}</span>
                          <span className="block break-all text-sm text-ink-soft">
                            {entry.target.email}
                          </span>
                        </>
                      )}
                    </td>
                    <td className="px-3 py-2">{entry.action}</td>
                    <td className="px-3 py-2">
                      {entry.kind === 'query' ? (
                        <StatusBadge status={entry.status} />
                      ) : (
                        <Badge label="Recorded" tone="ok" icon={ClipboardCheck} />
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {entry.kind === 'query' ? (entry.rowsReturned ?? '—') : '—'}
                    </td>
                    <td className="px-3 py-1">
                      <Button
                        variant="secondary"
                        onClick={(event) => {
                          returnFocus.current = event.currentTarget
                          setSelected(entry)
                        }}
                      >
                        Details
                        <span className="sr-only">
                          {' '}
                          for {entry.action} by {entry.userName}
                        </span>
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <Modal
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Audit entry"
        placement="right"
        returnFocusRef={returnFocus}
      >
        {selected && <AuditDetail entry={selected} canOpenAnswer={user?.role === 'reviewer'} />}
      </Modal>
    </Page>
  )
}

function Facts({ rows }: { rows: Array<[string, string]> }) {
  return (
    <dl className="divide-y divide-sage border-y border-sage">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-4 py-2">
          <dt className="text-ink-soft">{term}</dt>
          <dd className="min-w-0 break-all font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function AuditDetail({ entry, canOpenAnswer }: { entry: AuditEntry; canOpenAnswer: boolean }) {
  const { formatDateTime } = usePreferences()

  if (entry.kind === 'account') {
    return (
      <div className="space-y-5 p-4">
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">Action</p>
          <p className="mt-1 text-lg font-medium">{entry.action}</p>
          <div className="mt-2">
            <Badge label="Recorded" tone="ok" icon={ClipboardCheck} />
          </div>
        </div>
        <Facts
          rows={[
            ['Time', formatDateTime(entry.at)],
            ['Done by', entry.userName],
            ['Account', entry.target.name],
            ['Email', entry.target.email],
          ]}
        />
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">Detail</p>
          <p className="mt-1">{entry.detail || '—'}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-5 p-4">
      <div>
        <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">Question</p>
        <p className="mt-1 font-medium">{entry.question}</p>
        <div className="mt-2">
          <StatusBadge status={entry.status} />
        </div>
      </div>

      <Facts
        rows={[
          ['Time', formatDateTime(entry.at)],
          ['User', entry.userName],
          ['Action', entry.action],
          ['Rows returned', entry.rowsReturned === null ? '—' : String(entry.rowsReturned)],
          ['Duration', entry.durationMs ? formatDuration(entry.durationMs) : '—'],
          ['Run ID', entry.runId],
        ]}
      />

      {entry.note && (
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">Note</p>
          <p className="mt-1">{entry.note}</p>
        </div>
      )}

      {entry.validation.length > 0 && (
        <div>
          <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">
            Validation checks
          </p>
          <TrailDetailList details={entry.validation} />
        </div>
      )}

      {entry.sql && <SqlBlock attempts={[{ sql: entry.sql }]} defaultOpen />}

      {canOpenAnswer && (
        <Link
          to={`/history/${entry.runId}`}
          className="inline-flex min-h-11 items-center underline underline-offset-4"
        >
          Open the full answer
        </Link>
      )}
    </div>
  )
}
