export type Role = 'analyst' | 'reviewer' | 'admin'

export interface AuthUser {
  id: string
  name: string
  email: string
  role: Role
}

export interface SignInRequest {
  email: string
  password: string
}

/** Demo-only helper data. A real backend implementation does not provide this. */
export interface DemoAccount {
  label: string
  description: string
  email: string
  password: string
  /** "roles" accounts can sign in; "states" accounts show why sign-in is refused. */
  group: 'roles' | 'states'
}

// ---- Accounts and access requests -----------------------------------------------------

export type AccountStatus = 'pending' | 'active' | 'rejected' | 'deactivated'

/** What an administrator can see about an account. It never includes a password. */
export interface UserAccount {
  id: string
  name: string
  email: string
  /** Null until an administrator approves the request and picks a role. */
  role: Role | null
  status: AccountStatus
  requestedAt: string
  /** The reason the person gave when asking for access. Render as text only. */
  reason: string
  decidedBy?: string
  decidedAt?: string
  rejectionReason?: string
  deactivatedAt?: string
}

/** Deliberately has no role field: people cannot choose their own role. */
export interface SignUpRequest {
  name: string
  email: string
  password: string
  reason: string
}

// ---- Query runs ----------------------------------------------------------------------

export type RunStatus =
  | 'running'
  | 'success'
  | 'retried'
  | 'awaiting_approval'
  | 'rejected'
  | 'blocked'
  | 'failed'
  | 'timed_out'
  | 'no_rows'
  | 'cancelled'

export type TrailStepId = 'generated' | 'validated' | 'approved' | 'executed'

export type StepState =
  'done' | 'running' | 'pending' | 'waiting' | 'blocked' | 'failed' | 'rejected' | 'skipped'

export interface TrailDetail {
  text: string
  outcome: 'pass' | 'fail' | 'warn' | 'info'
}

export interface TrailStep {
  id: TrailStepId
  state: StepState
  summary: string
  details: TrailDetail[]
}

export interface ResultColumn {
  key: string
  label: string
  kind: 'text' | 'integer' | 'currency' | 'percent'
}

export type ResultValue = string | number | null
export type ResultRow = Record<string, ResultValue>

export type ChartUnit = 'percent' | 'integer' | 'currency'

/**
 * How an answer is visualised. Bars compare categories, lines show a trend over time, and a
 * single number is shown large. When none of these helps (a list of records), there is no
 * chart and the results table carries the answer.
 */
export type ChartSpec =
  | {
      kind: 'bar'
      title: string
      categoryKey: string
      /** Axis title for the categories, e.g. "Product category". */
      categoryLabel: string
      valueKey: string
      /** Axis title for the values, e.g. "Revenue growth". The unit is added automatically. */
      valueLabel: string
      unit: ChartUnit
      /** Category to emphasise (e.g. the answer to the question). */
      highlight?: string
    }
  | {
      kind: 'line'
      title: string
      xKey: string
      xLabel: string
      yKey: string
      yLabel: string
      unit: ChartUnit
    }
  | {
      kind: 'number'
      title: string
      valueKey: string
      valueLabel: string
      unit: ChartUnit
      caption?: string
    }

/** One SQL attempt. The last attempt is the one that ran (or was refused). */
export interface SqlAttempt {
  sql: string
  error?: string
}

export interface CostEstimate {
  rowsScanned: number
  planCost: number
  estimatedSeconds: number
}

export interface ApprovalInfo {
  reason: string
  estimate: CostEstimate
  decision?: 'approved' | 'rejected'
  decidedBy?: string
  decidedAt?: string
  rejectionReason?: string
}

export interface QueryRun {
  id: string
  question: string
  askedById: string
  askedByName: string
  createdAt: string
  status: RunStatus
  finding?: string
  attempts: SqlAttempt[]
  columns?: ResultColumn[]
  rows?: ResultRow[]
  chart?: ChartSpec
  /** Why there is no chart, shown under the table (e.g. a list of individual records). */
  noChartReason?: string
  trail: TrailStep[]
  executionMs?: number
  approval?: ApprovalInfo
  blocked?: { rule: string; explanation: string }
  error?: { title: string; message: string }
  /** Shown when the mock had to guess which example answer to use. */
  demoNote?: string
}

export interface RunSummary {
  id: string
  question: string
  askedByName: string
  createdAt: string
  status: RunStatus
  rowCount: number | null
}

export interface HistoryFilter {
  search?: string
  status?: RunStatus | 'all'
}

export type ScenarioId =
  | 'success'
  | 'trend'
  | 'single_value'
  | 'in_progress'
  | 'retried'
  | 'approval'
  | 'rejected'
  | 'blocked'
  | 'failed'
  | 'timed_out'
  | 'no_rows'

export interface ScenarioInfo {
  id: ScenarioId
  /** Name shown on the demo control. */
  label: string
  question: string
}

// ---- Approvals and audit --------------------------------------------------------------

export interface ApprovalRequest {
  id: string
  question: string
  requestedById: string
  requestedBy: string
  requestedAt: string
  sql: string
  reason: string
  estimate: CostEstimate
  status: 'pending' | 'approved' | 'rejected'
  decidedBy?: string
  decidedAt?: string
  rejectionReason?: string
}

export type ApprovalDecision = { approve: true } | { approve: false; reason: string }

interface AuditBase {
  id: string
  at: string
  /** Who did it. For an access request this is the person asking. */
  userId: string
  userName: string
  action: string
}

export interface QueryAuditEntry extends AuditBase {
  kind: 'query'
  question: string
  status: RunStatus
  rowsReturned: number | null
  runId: string
  validation: TrailDetail[]
  sql?: string
  durationMs?: number
  note?: string
}

/** Account administration: access requests, approvals, role changes, (de)activation. */
export interface AccountAuditEntry extends AuditBase {
  kind: 'account'
  target: { id: string; name: string; email: string }
  detail: string
}

export type AuditEntry = QueryAuditEntry | AccountAuditEntry

// ---- Schema ---------------------------------------------------------------------------

export interface SchemaColumn {
  name: string
  type: string
  nullable: boolean
  primaryKey: boolean
  references?: { table: string; column: string }
  /** Present when the column holds personal or otherwise sensitive data. */
  sensitive?: string
}

export interface SchemaTable {
  name: string
  description: string
  rowEstimate: number
  columns: SchemaColumn[]
}

export interface SchemaRelationship {
  from: { table: string; column: string }
  to: { table: string; column: string }
  kind: 'many-to-one'
}

export interface SchemaMetadata {
  database: string
  tables: SchemaTable[]
  relationships: SchemaRelationship[]
}

// ---- Contact --------------------------------------------------------------------------

export interface ContactMessage {
  name: string
  email: string
  subject: string
  message: string
}

// ---- Profile and preferences ----------------------------------------------------------

export type DateFormatId = 'medium' | 'iso' | 'dmy' | 'mdy'

export interface Preferences {
  /** An IANA time zone such as "UTC", or "browser" to use the device's zone. */
  timeZone: string
  dateFormat: DateFormatId
}

export interface UserProfile {
  id: string
  email: string
  role: Role
  displayName: string
  preferences: Preferences
}

/**
 * What a user may change about themselves. Email and role are deliberately absent, so the
 * type makes it impossible to ask for a role change. The backend must still ignore or reject
 * those fields if a client sends them.
 */
export interface ProfileUpdate {
  displayName: string
  preferences: Preferences
}

export interface PasswordChange {
  currentPassword: string
  newPassword: string
}
