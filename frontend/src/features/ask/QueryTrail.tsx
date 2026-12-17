import { useId, useState, type ComponentType } from 'react'
import {
  Ban,
  ChevronRight,
  Circle,
  CircleCheck,
  CircleMinus,
  CircleX,
  Hourglass,
  Info,
  Loader2,
  TriangleAlert,
} from 'lucide-react'
import { cn } from '../../lib/cn'
import type { Tone } from '../../lib/runStatus'
import type { StepState, TrailDetail, TrailStep, TrailStepId } from '../../services/types'

type IconType = ComponentType<{ className?: string; 'aria-hidden'?: boolean | 'true' }>

const STEP_LABEL: Record<TrailStepId, string> = {
  generated: 'Generated',
  validated: 'Validated',
  approved: 'Approved',
  executed: 'Executed',
}

const STATE_META: Record<StepState, { label: string; icon: IconType; tone: Tone }> = {
  done: { label: 'Done', icon: CircleCheck, tone: 'ok' },
  running: { label: 'Running', icon: Loader2, tone: 'neutral' },
  pending: { label: 'Not started', icon: Circle, tone: 'neutral' },
  waiting: { label: 'Needs approval', icon: Hourglass, tone: 'warning' },
  blocked: { label: 'Blocked', icon: Ban, tone: 'danger' },
  failed: { label: 'Failed', icon: CircleX, tone: 'danger' },
  rejected: { label: 'Rejected', icon: CircleX, tone: 'danger' },
  skipped: { label: 'Not run', icon: CircleMinus, tone: 'neutral' },
}

const TONE_TEXT: Record<Tone, string> = {
  ok: 'text-ink',
  warning: 'text-warning',
  danger: 'text-danger',
  neutral: 'text-ink-soft',
}

const DETAIL_META: Record<TrailDetail['outcome'], { icon: IconType; prefix: string; tone: Tone }> =
  {
    pass: { icon: CircleCheck, prefix: 'Passed: ', tone: 'ok' },
    fail: { icon: CircleX, prefix: 'Failed: ', tone: 'danger' },
    warn: { icon: TriangleAlert, prefix: 'Needs review: ', tone: 'warning' },
    info: { icon: Info, prefix: '', tone: 'neutral' },
  }

/** The step a reader most needs to see first when something stopped the run. */
function defaultOpenStep(steps: TrailStep[]): TrailStepId | null {
  return (
    steps.find((s) => s.state === 'blocked' || s.state === 'failed' || s.state === 'rejected')
      ?.id ??
    steps.find((s) => s.state === 'waiting')?.id ??
    null
  )
}

export function QueryTrail({ steps }: { steps: TrailStep[] }) {
  const baseId = useId()
  // `manual` stays null until the reader toggles a step, so the default follows the run state.
  const [manual, setManual] = useState<{ id: TrailStepId | null } | null>(null)
  const openId = manual ? manual.id : defaultOpenStep(steps)
  const openStep = steps.find((s) => s.id === openId)

  return (
    <div>
      <ol className="flex flex-col gap-2 md:flex-row md:flex-wrap md:items-center">
        {steps.map((step, index) => {
          const meta = STATE_META[step.state]
          const Icon = meta.icon
          const open = step.id === openId
          return (
            <li key={step.id} className="flex items-center gap-2">
              {index > 0 && (
                <ChevronRight aria-hidden="true" className="hidden size-4 text-ink-soft md:block" />
              )}
              <button
                type="button"
                aria-expanded={open}
                aria-controls={`${baseId}-panel`}
                onClick={() => setManual({ id: open ? null : step.id })}
                className={cn(
                  'flex min-h-11 w-full items-center gap-2 rounded-md border-2 px-3 py-1.5 text-left hover:bg-sage-tint md:w-auto',
                  open ? 'border-ink bg-sage-tint' : 'border-ink-soft bg-raised',
                )}
              >
                <Icon
                  aria-hidden="true"
                  className={cn(
                    'size-5 shrink-0',
                    TONE_TEXT[meta.tone],
                    step.state === 'running' && 'motion-safe:animate-spin',
                  )}
                />
                <span>
                  <span className="block font-medium leading-tight">{STEP_LABEL[step.id]}</span>
                  <span className={cn('block text-sm leading-tight', TONE_TEXT[meta.tone])}>
                    {meta.label}
                  </span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>

      {openStep && (
        <div
          id={`${baseId}-panel`}
          role="region"
          aria-label={`${STEP_LABEL[openStep.id]} details`}
          className="mt-3 rounded-md border border-ink-soft bg-raised p-3"
        >
          <p className="font-medium">{openStep.summary}</p>
          {openStep.details.length > 0 && <TrailDetailList details={openStep.details} />}
        </div>
      )}
    </div>
  )
}

export function TrailDetailList({ details }: { details: TrailDetail[] }) {
  return (
    <ul className="mt-2 space-y-1.5">
      {details.map((detail, index) => {
        const meta = DETAIL_META[detail.outcome]
        const DetailIcon = meta.icon
        return (
          <li key={index} className="flex items-start gap-2 text-sm">
            <DetailIcon
              aria-hidden="true"
              className={cn('mt-0.5 size-4 shrink-0', TONE_TEXT[meta.tone])}
            />
            <span className="min-w-0 break-words">
              <span className="sr-only">{meta.prefix}</span>
              {detail.text}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
