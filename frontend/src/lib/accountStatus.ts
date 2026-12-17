import type { AccountStatus } from '../services/types'
import type { Tone } from './runStatus'

export const ACCOUNT_STATUS: Readonly<Record<AccountStatus, { label: string; tone: Tone }>> = {
  pending: { label: 'Pending approval', tone: 'warning' },
  active: { label: 'Active', tone: 'ok' },
  rejected: { label: 'Rejected', tone: 'danger' },
  deactivated: { label: 'Deactivated', tone: 'neutral' },
}

export const ACCOUNT_STATUSES = Object.keys(ACCOUNT_STATUS) as AccountStatus[]
