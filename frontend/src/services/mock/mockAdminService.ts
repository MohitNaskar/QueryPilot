import { AdminError, type AdminService } from '../adminService'
import { ServiceError } from '../queryService'
import type { AuthUser, Role, UserAccount } from '../types'
import { accounts, findById, toUserAccount } from './accountStore'
import { recordAccountAudit } from './auditStore'
import { mockAuthService } from './mockAuthService'

const LATENCY_MS = 450

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

async function requireAdmin(): Promise<AuthUser> {
  const user = await mockAuthService.getSession()
  if (!user) throw new ServiceError('You are not signed in.')
  if (user.role !== 'admin') throw new ServiceError('Only administrators can do this.')
  return user
}

function target(id: string) {
  const account = findById(id)
  if (!account) throw new AdminError('not_found', 'That account no longer exists.')
  return account
}

const activeAdmins = () =>
  accounts.filter((account) => account.status === 'active' && account.role === 'admin')

function record(actor: AuthUser, action: string, subject: UserAccount, detail: string) {
  recordAccountAudit({
    at: new Date().toISOString(),
    userId: actor.id,
    userName: actor.name,
    action,
    target: { id: subject.id, name: subject.name, email: subject.email },
    detail,
  })
}

// History for the seeded accounts, so the audit log is not empty on first load.
function seedAudit() {
  const idByName = new Map(accounts.map((account) => [account.name, account.id]))
  for (const account of accounts) {
    const subject = { id: account.id, name: account.name, email: account.email }
    const log = (at: string, userId: string, userName: string, action: string, detail: string) =>
      recordAccountAudit({ at, userId, userName, action, target: subject, detail })

    if (account.decidedBy !== 'Initial setup') {
      log(
        account.requestedAt,
        account.id,
        account.name,
        'Access requested',
        'Account created as pending, with no role.',
      )
    }
    if (account.decidedBy && account.decidedAt && account.decidedBy !== 'Initial setup') {
      const adminId = idByName.get(account.decidedBy) ?? 'u-admin'
      if (account.status === 'rejected') {
        log(
          account.decidedAt,
          adminId,
          account.decidedBy,
          'Access request rejected',
          account.rejectionReason ?? '',
        )
      } else {
        log(
          account.decidedAt,
          adminId,
          account.decidedBy,
          'Account approved',
          `Approved as ${account.role}`,
        )
      }
    }
    if (account.status === 'deactivated' && account.deactivatedAt) {
      const adminId = idByName.get(account.decidedBy ?? '') ?? 'u-admin'
      log(
        account.deactivatedAt,
        adminId,
        account.decidedBy ?? 'Morgan Admin',
        'Account deactivated',
        'Sign-in disabled.',
      )
    }
  }
}
seedAudit()

export const mockAdminService: AdminService = {
  async listAccounts() {
    await requireAdmin()
    await wait(LATENCY_MS)
    return accounts.map(toUserAccount)
  },

  async approve(id, role) {
    const admin = await requireAdmin()
    await wait(LATENCY_MS)
    const account = target(id)
    if (account.status !== 'pending' && account.status !== 'rejected') {
      throw new AdminError('invalid_state', 'Only pending or rejected requests can be approved.')
    }
    account.status = 'active'
    account.role = role
    account.decidedBy = admin.name
    account.decidedAt = new Date().toISOString()
    account.rejectionReason = undefined
    record(admin, 'Account approved', account, `Approved as ${role}`)
    return toUserAccount(account)
  },

  async reject(id, reason) {
    const admin = await requireAdmin()
    await wait(LATENCY_MS)
    const account = target(id)
    if (account.status !== 'pending') {
      throw new AdminError('invalid_state', 'Only pending requests can be rejected.')
    }
    if (reason.trim().length < 10) {
      throw new AdminError('invalid_reason', 'Give a reason of at least 10 characters.')
    }
    account.status = 'rejected'
    account.role = null
    account.decidedBy = admin.name
    account.decidedAt = new Date().toISOString()
    account.rejectionReason = reason.trim()
    record(admin, 'Access request rejected', account, reason.trim())
    return toUserAccount(account)
  },

  async changeRole(id, role: Role) {
    const admin = await requireAdmin()
    await wait(LATENCY_MS)
    const account = target(id)
    if (account.id === admin.id) {
      throw new AdminError('self_role_change', 'You cannot change your own role.')
    }
    if (account.status !== 'active' || !account.role) {
      throw new AdminError('invalid_state', 'Only active accounts have a role to change.')
    }
    if (account.role === role) {
      throw new AdminError('invalid_state', `This account is already ${role}.`)
    }
    if (account.role === 'admin' && activeAdmins().length <= 1) {
      throw new AdminError('last_admin', 'There must always be at least one active administrator.')
    }
    const previous = account.role
    account.role = role
    record(admin, 'Role changed', account, `${previous} → ${role}`)
    return toUserAccount(account)
  },

  async deactivate(id) {
    const admin = await requireAdmin()
    await wait(LATENCY_MS)
    const account = target(id)
    if (account.status !== 'active') {
      throw new AdminError('invalid_state', 'Only active accounts can be deactivated.')
    }
    if (account.role === 'admin' && activeAdmins().length <= 1) {
      throw new AdminError('last_admin', 'You cannot deactivate the last active administrator.')
    }
    account.status = 'deactivated'
    account.deactivatedAt = new Date().toISOString()
    record(
      admin,
      'Account deactivated',
      account,
      'Sign-in disabled. The role is kept for reactivation.',
    )
    return toUserAccount(account)
  },

  async reactivate(id) {
    const admin = await requireAdmin()
    await wait(LATENCY_MS)
    const account = target(id)
    if (account.status !== 'deactivated') {
      throw new AdminError('invalid_state', 'Only deactivated accounts can be reactivated.')
    }
    account.status = 'active'
    account.deactivatedAt = undefined
    record(admin, 'Account reactivated', account, `Sign-in restored as ${account.role}`)
    return toUserAccount(account)
  },
}
