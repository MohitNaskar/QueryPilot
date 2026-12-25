import { lazy, Suspense, useState } from 'react'
import { RotateCcw, X } from 'lucide-react'
import { usePreferences } from '../../app/usePreferences'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { StatusBadge } from '../../components/ui/StatusBadge'
import { formatDuration, formatInteger } from '../../lib/format'
import type { QueryRun } from '../../services/types'
import { QueryTrail } from './QueryTrail'
import { NumberTile } from './NumberTile'
import { ResultsTable } from './ResultsTable'
import { SqlBlock } from './SqlBlock'

// Recharts is large, so it is only fetched when an answer actually has a chart.
const ResultChart = lazy(() =>
  import('./ResultChart').then((module) => ({ default: module.ResultChart })),
)

interface AnswerCardProps {
  run: QueryRun
  /** Omit on read-only views such as History. */
  onCancel?: (id: string) => void
  onRetry?: (question: string) => void
}

function SectionHeading({ children }: { children: string }) {
  return (
    <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-ink-soft">{children}</h3>
  )
}

function StateBanner({ run, onRetry, onCancel, cancelling }: { run: QueryRun; onRetry?: (question: string) => void; onCancel?: () => void; cancelling?: boolean }) {
  const { approval } = run
  switch (run.status) {
    case 'awaiting_approval':
      return (
        <Alert tone="warning" title="Waiting for approval">
          <p>{approval?.reason}</p>
          {approval && (
            <p className="mt-1">
              Estimated cost: about {formatInteger(approval.estimate.rowsScanned)} rows scanned,
              plan cost {formatInteger(approval.estimate.planCost)}, roughly{' '}
              {approval.estimate.estimatedSeconds} s. A reviewer must approve it first. It has not
              run.
            </p>
          )}
          {onCancel && (
            <Button
              variant="secondary"
              className="mt-3"
              loading={cancelling}
              disabled={cancelling}
              icon={<X aria-hidden="true" className="size-4" />}
              onClick={onCancel}
            >
              {cancelling ? 'Discarding…' : 'Discard query'}
            </Button>
          )}
        </Alert>
      )
    case 'rejected':
      return (
        <Alert tone="error" title={`Rejected by ${approval?.decidedBy ?? 'a reviewer'}`}>
          <p>{approval?.rejectionReason}</p>
          <p className="mt-1">The query was not run and no data was returned.</p>
        </Alert>
      )
    case 'blocked':
      return (
        <Alert tone="error" title="Blocked by validation">
          <p>{run.blocked?.explanation}</p>
          <p className="mt-1">Rule: {run.blocked?.rule}</p>
        </Alert>
      )
    case 'failed':
    case 'timed_out':
      return (
        <Alert tone="error" title={run.error?.title ?? 'The query failed'}>
          <p>{run.error?.message}</p>
          {onRetry && (
            <Button
              variant="secondary"
              className="mt-3"
              icon={<RotateCcw aria-hidden="true" className="size-4" />}
              onClick={() => onRetry(run.question)}
            >
              Try again
            </Button>
          )}
        </Alert>
      )
    case 'no_rows':
      return (
        <Alert tone="info" title="No rows returned">
          The query was valid and ran, but nothing matched. Check the spelling of values or widen
          the filter, then ask again.
        </Alert>
      )
    case 'retried':
      return (
        <Alert tone="info" title="Corrected after 1 retry">
          The first SQL failed ({run.attempts[0]?.error}). It was corrected and checked again before
          it ran. Both versions are shown under SQL.
        </Alert>
      )
    case 'cancelled':
      return (
        <Alert tone="info" title="Cancelled">
          You cancelled this question before it finished. No results were returned.
        </Alert>
      )
    default:
      return null
  }
}

export function AnswerCard({ run, onCancel, onRetry }: AnswerCardProps) {
  const { formatDateTime } = usePreferences()
  const [cancelling, setCancelling] = useState(false)
  const running = run.status === 'running'
  const runningStep = run.trail.find((s) => s.state === 'running')
  const hasRows = run.columns && run.rows && run.rows.length > 0
  const sqlOpen = ['retried', 'blocked', 'failed', 'timed_out'].includes(run.status)

  function handleCancel() {
    setCancelling(true)
    onCancel?.(run.id)
  }

  return (
    <article aria-labelledby={`q-${run.id}`} className="space-y-5 py-6">
      <header>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h2 id={`q-${run.id}`} className="min-w-0 text-xl font-semibold tracking-tight">
            {run.question}
          </h2>
          <StatusBadge status={run.status} />
        </div>
        <p className="mt-1 text-sm text-ink-soft">
          {run.askedByName} · {formatDateTime(run.createdAt)}
        </p>
      </header>

      {running && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-ink-soft bg-raised p-3">
          <p role="status">{cancelling ? 'Cancelling…' : (runningStep?.summary ?? 'Working…')}</p>
          {onCancel && (
            <Button
              variant="secondary"
              loading={cancelling}
              disabled={cancelling}
              icon={<X aria-hidden="true" className="size-4" />}
              onClick={handleCancel}
            >
              Cancel
              <span className="sr-only"> this question</span>
            </Button>
          )}
        </div>
      )}

      <StateBanner run={run} onRetry={onRetry} onCancel={onCancel ? handleCancel : undefined} cancelling={cancelling} />

      {run.demoNote && (
        <p className="text-sm text-ink-soft">
          <span className="mr-1.5 rounded border border-ink px-1.5 text-xs font-semibold tracking-wide text-ink">
            DEMO
          </span>
          {run.demoNote}
        </p>
      )}

      {run.finding && (
        <section aria-label="Finding">
          <SectionHeading>Finding</SectionHeading>
          <p className="text-lg leading-relaxed">{run.finding}</p>
        </section>
      )}

      {run.chart && hasRows && (
        <section aria-label="Chart">
          <SectionHeading>{run.chart.kind === 'number' ? 'Value' : 'Chart'}</SectionHeading>
          {run.chart.kind === 'number' ? (
            <NumberTile spec={run.chart} rows={run.rows!} />
          ) : (
            <Suspense
              fallback={
                <p role="status" className="text-ink-soft">
                  Loading chart…
                </p>
              }
            >
              <ResultChart spec={run.chart} rows={run.rows!} />
            </Suspense>
          )}
        </section>
      )}

      {hasRows && (
        <section aria-label="Results">
          <SectionHeading>
            {`Results · ${run.rows!.length} ${run.rows!.length === 1 ? 'row' : 'rows'}${
              run.executionMs ? ` · ${formatDuration(run.executionMs)}` : ''
            }`}
          </SectionHeading>
          <ResultsTable
            columns={run.columns!}
            rows={run.rows!}
            caption={`Results for: ${run.question}`}
          />
          {!run.chart && run.noChartReason && (
            <p className="mt-2 text-sm text-ink-soft">{run.noChartReason}</p>
          )}
        </section>
      )}

      {run.attempts.length > 0 && (
        <section aria-label="SQL">
          <SqlBlock key={`${run.id}-${run.status}`} attempts={run.attempts} defaultOpen={sqlOpen} />
        </section>
      )}

      <section aria-label="Query trail">
        <SectionHeading>Query trail</SectionHeading>
        <QueryTrail steps={run.trail} />
      </section>
    </article>
  )
}
