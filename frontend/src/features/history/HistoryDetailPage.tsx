import { useCallback } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { Page } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { queryService } from '../../services'
import { AnswerCard } from '../ask/AnswerCard'

const CANCELLABLE = new Set(['running', 'awaiting_approval'])

export function HistoryDetailPage() {
  usePageTitle('Past answer')
  const { runId = '' } = useParams()
  const load = useCallback(() => queryService.getRun(runId), [runId])
  const { state, reload } = useAsyncData(load)

  const handleCancel = useCallback(
    async (id: string) => {
      await queryService.cancelRun(id)
      reload()
    },
    [reload],
  )

  return (
    <Page narrow>
      <Link
        to="/history"
        className="mb-2 inline-flex min-h-11 items-center gap-1.5 underline underline-offset-4"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        Back to history
      </Link>

      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading answer…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="The answer could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}
      {state.status === 'ready' && !state.data && (
        <Alert tone="info" title="Question not found">
          It may not exist, or it belongs to another user.
        </Alert>
      )}
      {state.status === 'ready' && state.data && (
        <AnswerCard
          run={state.data}
          onCancel={CANCELLABLE.has(state.data.status) ? handleCancel : undefined}
        />
      )}
    </Page>
  )
}
