import {
  Ban,
  CircleCheck,
  CircleMinus,
  CircleX,
  Hourglass,
  Loader2,
  RefreshCw,
  SearchX,
  TimerOff,
  TriangleAlert,
} from 'lucide-react'
import { RUN_STATUS } from '../../lib/runStatus'
import type { RunStatus } from '../../services/types'
import { Badge, type BadgeIcon } from './Badge'

const ICONS: Record<RunStatus, BadgeIcon> = {
  running: Loader2,
  success: CircleCheck,
  retried: RefreshCw,
  awaiting_approval: Hourglass,
  rejected: CircleX,
  blocked: Ban,
  failed: TriangleAlert,
  timed_out: TimerOff,
  no_rows: SearchX,
  cancelled: CircleMinus,
}

export function StatusBadge({ status }: { status: RunStatus }) {
  const { label, tone } = RUN_STATUS[status]
  return <Badge label={label} tone={tone} icon={ICONS[status]} spin={status === 'running'} />
}
