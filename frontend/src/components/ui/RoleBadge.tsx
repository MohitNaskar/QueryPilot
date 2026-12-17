import { ShieldCheck, UserCog, UserRound } from 'lucide-react'
import { ROLE_LABEL } from '../../lib/access'
import type { Role } from '../../services/types'

const ICONS = { analyst: UserRound, reviewer: ShieldCheck, admin: UserCog } as const

/** Role shown as icon + text so it never depends on colour. */
export function RoleBadge({ role }: { role: Role }) {
  const Icon = ICONS[role]
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-ink-soft px-2 py-0.5 text-sm font-medium">
      <Icon aria-hidden="true" className="size-4" />
      {ROLE_LABEL[role]}
    </span>
  )
}
