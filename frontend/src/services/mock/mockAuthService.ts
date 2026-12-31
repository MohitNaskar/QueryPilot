import { AuthError, type AuthService } from '../authService'
import type { AuthUser } from '../types'
import {
  accounts,
  findByEmail,
  findById,
  makeCredential,
  normalizeEmail,
  verifyPassword,
} from './accountStore'
import { recordAccountAudit } from './auditStore'
import { DEMO_ACCOUNTS } from './demoAccounts'

// Only the user id and expiry are kept in the tab. The role and name are always read from the
// account directory, so a deactivation or role change takes effect on the next session check.
// A real backend uses a secure HTTP-only session cookie instead.
const SESSION_KEY = 'querypilot.demo-session'
const SESSION_TTL_MS = 30 * 60 * 1000
const LATENCY_MS = 700

interface StoredSession {
  userId: string
  expiresAt: number
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

function readSession(): StoredSession | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as StoredSession) : null
  } catch {
    return null
  }
}

export const mockAuthService: AuthService = {
  demoAccounts: DEMO_ACCOUNTS,

  async getSession() {
    const session = readSession()
    if (!session) return null
    if (session.expiresAt <= Date.now()) {
      sessionStorage.removeItem(SESSION_KEY)
      return null
    }
    const account = findById(session.userId)
    if (!account || account.status !== 'active' || !account.role) {
      sessionStorage.removeItem(SESSION_KEY)
      return null
    }
    const user: AuthUser = {
      id: account.id,
      name: account.name,
      email: account.email,
      role: account.role,
    }
    return user
  },

  async signIn({ email, password }) {
    await wait(LATENCY_MS)
    const account = findByEmail(email)
    const correct = account ? await verifyPassword(account, password) : false
    // One generic error for an unknown email and a wrong password alike.
    if (!account || !correct) {
      throw new AuthError('invalid_credentials', 'Email or password is incorrect.')
    }

    // Only now, with correct credentials, is the account state revealed. None of these creates
    // a session, so the person cannot enter the app.
    if (account.status === 'pending') {
      throw new AuthError('account_pending', 'Your account is waiting for admin approval.')
    }
    if (account.status === 'rejected') {
      throw new AuthError(
        'account_rejected',
        'Your access request was rejected.',
        account.rejectionReason,
      )
    }
    if (account.status === 'deactivated' || !account.role) {
      throw new AuthError('account_deactivated', 'Your account has been deactivated.')
    }

    const session: StoredSession = { userId: account.id, expiresAt: Date.now() + SESSION_TTL_MS }
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
    return { id: account.id, name: account.name, email: account.email, role: account.role }
  },

  async signOut() {
    sessionStorage.removeItem(SESSION_KEY)
  },

  async signUp({ name, email, password, reason }) {
    await wait(LATENCY_MS + 200)
    const cleanEmail = normalizeEmail(email)
    if (
      name.trim().length < 2 ||
      !cleanEmail.includes('@') ||
      password.length < 12 ||
      reason.trim().length < 10
    ) {
      throw new AuthError('unavailable', 'The request could not be sent.')
    }
    // Same outcome for an email that already has an account, so this cannot be used to find out
    // who is registered. Nothing is created in that case.
    if (findByEmail(cleanEmail)) return

    const id = `u-${crypto.randomUUID().slice(0, 8)}`
    accounts.push({
      id,
      name: name.trim(),
      email: cleanEmail,
      role: null,
      status: 'pending',
      requestedAt: new Date().toISOString(),
      reason: reason.trim(),
      credential: await makeCredential(password),
    })
    recordAccountAudit({
      at: new Date().toISOString(),
      userId: id,
      userName: name.trim(),
      action: 'Access requested',
      target: { id, name: name.trim(), email: cleanEmail },
      detail: 'Account created as pending, with no role.',
    })
  },

  expireSession() {
    const session = readSession()
    if (session) {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({ ...session, expiresAt: 0 }))
    }
  },

  async requestPasswordReset(email: string): Promise<void> {
    await wait(LATENCY_MS)
    const account = findByEmail(email)
    if (!account || account.status !== 'active') return // same no-op as backend
    console.info(`[mockAuthService] Password reset requested for ${email} (ConsoleSender stub)`)
  },

  async resetPassword(token: string, _newPassword: string): Promise<void> {
    await wait(LATENCY_MS)
    // The mock has no token store, so any non-empty token is treated as invalid.
    if (!token) throw new Error('This link is invalid or has expired.')
    // No-op in mock: the account store has no password update path needed for demo.
    console.info('[mockAuthService] Password reset completed (mock stub).')
  },
}
