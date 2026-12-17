import type { UserAccount } from '../types'
import { DEMO_PASSWORD } from './demoAccounts'

// Mock account directory, held in memory only (it resets on reload and is never written to
// browser storage). A password is kept only as a salted SHA-256 digest so the demo can tell
// "correct credentials, account pending" from "wrong password". A real backend uses a slow,
// purpose-built hash such as Argon2 or bcrypt, and never keeps anything readable in the browser.

type Credential = { kind: 'demo' } | { kind: 'digest'; salt: string; digest: string }

export interface StoredAccount extends UserAccount {
  /** Null for seeded people who cannot sign in during the demo. */
  credential: Credential | null
}

const hoursAgo = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString()
const daysAgo = (days: number) => hoursAgo(days * 24)

const person = (
  id: string,
  name: string,
  email: string,
  rest: Partial<StoredAccount> & Pick<StoredAccount, 'status' | 'role' | 'reason'>,
): StoredAccount => ({
  id,
  name,
  email,
  requestedAt: daysAgo(30),
  credential: null,
  ...rest,
})

export const accounts: StoredAccount[] = [
  person('u-analyst', 'Alex Analyst', 'analyst@demo.querypilot.test', {
    role: 'analyst',
    status: 'active',
    reason: 'Weekly sales reporting.',
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(29),
    credential: { kind: 'demo' },
  }),
  person('u-reviewer', 'Riley Reviewer', 'reviewer@demo.querypilot.test', {
    role: 'reviewer',
    status: 'active',
    reason: 'Reviewing expensive and sensitive queries for the data team.',
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(29),
    credential: { kind: 'demo' },
  }),
  person('u-admin', 'Morgan Admin', 'admin@demo.querypilot.test', {
    role: 'admin',
    status: 'active',
    reason: 'Administers QueryPilot accounts.',
    decidedBy: 'Initial setup',
    decidedAt: daysAgo(60),
    requestedAt: daysAgo(60),
    credential: { kind: 'demo' },
  }),
  person('u-admin-2', 'Quinn Ortiz', 'quinn.ortiz@example.test', {
    role: 'admin',
    status: 'active',
    reason: 'Second administrator for cover.',
    decidedBy: 'Initial setup',
    decidedAt: daysAgo(55),
    requestedAt: daysAgo(55),
  }),
  person('u-sam', 'Sam Okafor', 'sam.okafor@example.test', {
    role: 'analyst',
    status: 'active',
    reason: 'Product analytics.',
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(20),
  }),
  person('u-priya', 'Priya Nair', 'priya.nair@example.test', {
    role: 'analyst',
    status: 'active',
    reason: 'Supply chain reporting.',
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(12),
  }),
  person('u-jonas', 'Jonas Weber', 'jonas.weber@example.test', {
    role: 'reviewer',
    status: 'active',
    reason: 'Data governance reviewer.',
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(18),
  }),
  person('u-pending', 'Casey Pending', 'pending@demo.querypilot.test', {
    role: null,
    status: 'pending',
    reason: 'I need to review churn numbers for the customer support team.',
    requestedAt: hoursAgo(3),
    credential: { kind: 'demo' },
  }),
  person('u-dana', 'Dana Whitfield', 'dana.whitfield@example.test', {
    role: null,
    status: 'pending',
    reason: 'Joining finance. I need revenue by category for the month-end close.',
    requestedAt: hoursAgo(20),
  }),
  person('u-marcus', 'Marcus Lee', 'marcus.lee@example.test', {
    role: null,
    status: 'pending',
    reason:
      'Contractor on the marketing analytics project. I need read access to campaign order data. My manager is Priya Nair.',
    requestedAt: daysAgo(2),
  }),
  person('u-elena', 'Elena Petrova', 'elena.petrova@example.test', {
    role: null,
    status: 'pending',
    reason: 'New operations analyst; I will be building the weekly fulfilment report.',
    requestedAt: daysAgo(3),
  }),
  person('u-rejected', 'Jamie Rejected', 'rejected@demo.querypilot.test', {
    role: null,
    status: 'rejected',
    reason: 'I would like to explore the customer table.',
    requestedAt: daysAgo(9),
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(8),
    rejectionReason: 'Please request access through your manager first.',
    credential: { kind: 'demo' },
  }),
  person('u-tom', 'Tom Hargrove', 'tom.hargrove@example.test', {
    role: null,
    status: 'rejected',
    reason: 'Curious about the data.',
    requestedAt: daysAgo(14),
    decidedBy: 'Quinn Ortiz',
    decidedAt: daysAgo(13),
    rejectionReason: 'No business need given.',
  }),
  person('u-deactivated', 'Drew Deactivated', 'deactivated@demo.querypilot.test', {
    role: 'analyst',
    status: 'deactivated',
    reason: 'Regional sales reporting.',
    requestedAt: daysAgo(70),
    decidedBy: 'Morgan Admin',
    decidedAt: daysAgo(69),
    deactivatedAt: daysAgo(6),
    credential: { kind: 'demo' },
  }),
  person('u-ravi', 'Ravi Menon', 'ravi.menon@example.test', {
    role: 'reviewer',
    status: 'deactivated',
    reason: 'Reviewer on the finance team.',
    requestedAt: daysAgo(90),
    decidedBy: 'Quinn Ortiz',
    decidedAt: daysAgo(89),
    deactivatedAt: daysAgo(25),
  }),
]

export const normalizeEmail = (email: string) => email.trim().toLowerCase()

export const findByEmail = (email: string) =>
  accounts.find((account) => account.email === normalizeEmail(email))

export const findById = (id: string) => accounts.find((account) => account.id === id)

export function toUserAccount(account: StoredAccount): UserAccount {
  // Drops the credential so it can never reach the UI.
  const { credential, ...rest } = account
  void credential
  return rest
}

async function digest(salt: string, password: string): Promise<string> {
  const bytes = new TextEncoder().encode(`${salt}:${password}`)
  const hash = await crypto.subtle.digest('SHA-256', bytes)
  return [...new Uint8Array(hash)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function makeCredential(password: string): Promise<Credential> {
  const salt = crypto.randomUUID()
  return { kind: 'digest', salt, digest: await digest(salt, password) }
}

export async function verifyPassword(account: StoredAccount, password: string): Promise<boolean> {
  const credential = account.credential
  if (!credential) return false
  if (credential.kind === 'demo') return password === DEMO_PASSWORD
  return (await digest(credential.salt, password)) === credential.digest
}

export function renameAccount(id: string, name: string) {
  const account = findById(id)
  if (account) account.name = name
}
