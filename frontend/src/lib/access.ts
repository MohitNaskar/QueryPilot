import type { Role } from '../services/types'

export interface NavItem {
  label: string
  to: string
  /** Roles that see this screen. Hiding a link is a convenience, not security. */
  roles: readonly Role[]
}

// Administrators manage accounts and read the audit log. They do not run or approve queries.
const QUERY_USERS: readonly Role[] = ['analyst', 'reviewer']

export const NAV_ITEMS: readonly NavItem[] = [
  { label: 'Ask', to: '/ask', roles: QUERY_USERS },
  { label: 'Schema', to: '/schema', roles: QUERY_USERS },
  { label: 'History', to: '/history', roles: QUERY_USERS },
  { label: 'Users', to: '/admin/users', roles: ['admin'] },
  { label: 'Audit log', to: '/audit', roles: ['reviewer', 'admin'] },
  { label: 'Approvals', to: '/approvals', roles: ['reviewer'] },
]

export const ROLE_LABEL: Readonly<Record<Role, string>> = {
  analyst: 'Analyst',
  reviewer: 'Reviewer',
  admin: 'Administrator',
}

export function navItemsFor(role: Role): NavItem[] {
  return NAV_ITEMS.filter((item) => item.roles.includes(role))
}

/** Where a signed-in user lands by default. */
export function homePath(role: Role): string {
  return role === 'admin' ? '/admin/users' : '/ask'
}

/** True unless the path belongs to a screen this role does not get. Used to pick a return page. */
export function canAccess(role: Role, path: string): boolean {
  const item = NAV_ITEMS.find((entry) => new RegExp(`^${entry.to}([/?#]|$)`).test(path))
  return item ? item.roles.includes(role) : true
}

export function homeLabel(role: Role): string {
  return role === 'admin' ? 'Go to Users' : 'Go to Ask'
}
