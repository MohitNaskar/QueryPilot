import { Ban, CircleCheck, CircleX, Hourglass } from 'lucide-react'
import { ACCOUNT_STATUS } from '../../lib/accountStatus'
import type { AccountStatus } from '../../services/types'
import { Badge, type BadgeIcon } from './Badge'

const ICONS: Record<AccountStatus, BadgeIcon> = {
  pending: Hourglass,
  active: CircleCheck,
  rejected: CircleX,
  deactivated: Ban,
}

export function AccountStatusBadge({ status }: { status: AccountStatus }) {
  const { label, tone } = ACCOUNT_STATUS[status]
  return <Badge label={label} tone={tone} icon={ICONS[status]} />
}
