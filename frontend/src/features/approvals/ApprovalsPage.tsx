import { useCallback, useId, useRef, useState } from 'react'
import { Check, X } from 'lucide-react'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Modal } from '../../components/ui/Modal'
import { TextAreaField } from '../../components/ui/TextAreaField'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { useAuth } from '../../app/useAuth'
import { usePreferences } from '../../app/usePreferences'
import { formatInteger } from '../../lib/format'
import { queryService } from '../../services'
import type { ApprovalRequest } from '../../services/types'
import { SqlBlock } from '../ask/SqlBlock'

const MIN_REASON = 10

export function ApprovalsPage() {
  usePageTitle('Approvals')
  const { formatDateTime } = usePreferences()
  const { user } = useAuth()
  const load = useCallback(() => queryService.listApprovals(), [])
  const { state, reload } = useAsyncData(load)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [rejecting, setRejecting] = useState<ApprovalRequest | null>(null)
  const rejectTrigger = useRef<HTMLElement | null>(null)

  async function decide(id: string, decision: Parameters<typeof queryService.decideApproval>[1]) {
    setBusyId(id)
    setError(null)
    try {
      await queryService.decideApproval(id, decision)
      setRejecting(null)
      reload()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The decision could not be saved.')
    } finally {
      setBusyId(null)
    }
  }

  const pending = state.status === 'ready' ? state.data.filter((r) => r.status === 'pending') : []
  const decided = state.status === 'ready' ? state.data.filter((r) => r.status !== 'pending') : []

  return (
    <Page narrow>
      <PageHeader
        title="Approvals"
        description="Queries that were flagged as expensive or sensitive and wait for a reviewer. Nothing runs until it is approved."
      />

      {error && (
        <Alert tone="error" title="The decision was not saved" role="alert" className="mb-4">
          {error}
        </Alert>
      )}
      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading approvals…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="Approvals could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}

      {state.status === 'ready' && (
        <div className="space-y-10">
          <section aria-labelledby="pending-heading">
            <h2 id="pending-heading" className="text-xl font-semibold">
              Waiting for review ({pending.length})
            </h2>
            {pending.length === 0 ? (
              <p className="mt-3 border-y border-sage py-6 text-ink-soft">
                Nothing is waiting. Flagged queries from analysts appear here.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-sage border-y border-sage">
                {pending.map((request) => {
                  const own = request.requestedById === user?.id
                  const busy = busyId === request.id
                  return (
                    <li key={request.id} className="space-y-4 py-5">
                      <div>
                        <h3 className="text-lg font-semibold">{request.question}</h3>
                        <p className="text-sm text-ink-soft">
                          Requested by {request.requestedBy} · {formatDateTime(request.requestedAt)}
                        </p>
                      </div>
                      <Alert tone="warning" title="Why it was flagged">
                        {request.reason}
                      </Alert>
                      <dl className="grid grid-cols-3 gap-3 text-sm">
                        <div>
                          <dt className="text-ink-soft">Rows scanned</dt>
                          <dd className="font-medium">
                            ~{formatInteger(request.estimate.rowsScanned)}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-ink-soft">Plan cost</dt>
                          <dd className="font-medium">
                            {formatInteger(request.estimate.planCost)}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-ink-soft">Estimated time</dt>
                          <dd className="font-medium">~{request.estimate.estimatedSeconds} s</dd>
                        </div>
                      </dl>
                      <SqlBlock attempts={[{ sql: request.sql }]} />
                      {own && (
                        <p className="text-sm text-ink-soft">
                          This is your own request, so another reviewer must decide it.
                        </p>
                      )}
                      <div className="flex flex-wrap gap-3">
                        <Button
                          disabled={own || busyId !== null}
                          loading={busy}
                          icon={<Check aria-hidden="true" className="size-5" />}
                          onClick={() => void decide(request.id, { approve: true })}
                        >
                          Approve
                          <span className="sr-only"> {request.question}</span>
                        </Button>
                        <Button
                          variant="secondary"
                          disabled={own || busyId !== null}
                          icon={<X aria-hidden="true" className="size-5" />}
                          onClick={(event) => {
                            rejectTrigger.current = event.currentTarget
                            setError(null)
                            setRejecting(request)
                          }}
                        >
                          Reject
                          <span className="sr-only"> {request.question}</span>
                        </Button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>

          <section aria-labelledby="decided-heading">
            <h2 id="decided-heading" className="text-xl font-semibold">
              Decided
            </h2>
            {decided.length === 0 ? (
              <p className="mt-3 text-ink-soft">No decisions yet.</p>
            ) : (
              <ul className="mt-3 divide-y divide-sage border-y border-sage">
                {decided.map((request) => (
                  <li key={request.id} className="py-3">
                    <p className="font-medium">{request.question}</p>
                    <p className="text-sm">
                      <span className="font-semibold">
                        {request.status === 'approved' ? 'Approved' : 'Rejected'}
                      </span>{' '}
                      by {request.decidedBy}
                      {request.decidedAt && ` · ${formatDateTime(request.decidedAt)}`}
                    </p>
                    {request.rejectionReason && (
                      <p className="text-sm text-ink-soft">Reason: {request.rejectionReason}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      <Modal
        open={rejecting !== null}
        onClose={() => setRejecting(null)}
        title="Reject this query"
        placement="center"
        returnFocusRef={rejectTrigger}
      >
        {rejecting && (
          <RejectForm
            request={rejecting}
            busy={busyId === rejecting.id}
            error={error}
            onCancel={() => setRejecting(null)}
            onConfirm={(reason) => void decide(rejecting.id, { approve: false, reason })}
          />
        )}
      </Modal>
    </Page>
  )
}

function RejectForm({
  request,
  busy,
  error,
  onCancel,
  onConfirm,
}: {
  request: ApprovalRequest
  busy: boolean
  error: string | null
  onCancel: () => void
  onConfirm: (reason: string) => void
}) {
  const [reason, setReason] = useState('')
  const [touched, setTouched] = useState(false)
  const id = useId()
  const problem =
    touched && reason.trim().length < MIN_REASON
      ? `Give a reason of at least ${MIN_REASON} characters so the analyst knows what to change.`
      : null

  return (
    <form
      noValidate
      className="space-y-4 p-4"
      onSubmit={(event) => {
        event.preventDefault()
        setTouched(true)
        if (reason.trim().length >= MIN_REASON) onConfirm(reason.trim())
        else document.getElementById(`${id}-reason`)?.focus()
      }}
    >
      <p>
        You are rejecting <span className="font-medium">“{request.question}”</span>. The analyst
        will see your reason. The query will not run.
      </p>
      {error && (
        <Alert tone="error" title="The decision was not saved" role="alert">
          {error}
        </Alert>
      )}
      <TextAreaField
        id={`${id}-reason`}
        label="Reason for rejecting"
        value={reason}
        error={problem}
        onChange={(event) => setReason(event.target.value)}
        onBlur={() => setTouched(true)}
      />
      <div className="flex flex-wrap justify-end gap-3">
        <Button variant="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" variant="danger" loading={busy}>
          Reject query
        </Button>
      </div>
    </form>
  )
}
