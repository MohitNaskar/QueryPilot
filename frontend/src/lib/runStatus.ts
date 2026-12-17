import type { RunStatus } from '../services/types'

export type Tone = 'ok' | 'warning' | 'danger' | 'neutral'

export const RUN_STATUS: Readonly<Record<RunStatus, { label: string; tone: Tone }>> = {
  running: { label: 'In progress', tone: 'neutral' },
  success: { label: 'Answered', tone: 'ok' },
  retried: { label: 'Corrected and answered', tone: 'ok' },
  awaiting_approval: { label: 'Waiting for approval', tone: 'warning' },
  rejected: { label: 'Rejected by reviewer', tone: 'danger' },
  blocked: { label: 'Blocked by validation', tone: 'danger' },
  failed: { label: 'Execution failed', tone: 'danger' },
  timed_out: { label: 'Timed out', tone: 'danger' },
  no_rows: { label: 'No rows returned', tone: 'neutral' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
}

export const STATUS_FILTER_OPTIONS = (Object.keys(RUN_STATUS) as RunStatus[]).filter(
  (status) => status !== 'running',
)
