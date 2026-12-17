import type { Role, UserAccount } from './types'

export type AdminErrorCode =
  'self_role_change' | 'last_admin' | 'invalid_state' | 'invalid_reason' | 'not_found'

/** A rule the administrator tried to break, as opposed to a service failure. */
export class AdminError extends Error {
  code: AdminErrorCode

  constructor(code: AdminErrorCode, message: string) {
    super(message)
    this.name = 'AdminError'
    this.code = code
  }
}

/** Roles an administrator may give when approving a request. */
export type ApprovableRole = 'analyst' | 'reviewer'

/**
 * Contract for account administration. Every method is admin-only and is written to the audit
 * log by the server. The backend must check the caller's role on each request: hiding the Users
 * page in the UI protects nothing.
 *
 * Rules the server must enforce: an admin cannot change their own role, and the last active
 * admin cannot be deactivated.
 */
export interface AdminService {
  listAccounts(): Promise<UserAccount[]>
  approve(id: string, role: ApprovableRole): Promise<UserAccount>
  reject(id: string, reason: string): Promise<UserAccount>
  changeRole(id: string, role: Role): Promise<UserAccount>
  deactivate(id: string): Promise<UserAccount>
  reactivate(id: string): Promise<UserAccount>
}
