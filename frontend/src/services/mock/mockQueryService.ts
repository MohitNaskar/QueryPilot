import { ServiceError, type QueryService } from '../queryService'
import type {
  ApprovalDecision,
  ApprovalRequest,
  ContactMessage,
  HistoryFilter,
  QueryAuditEntry,
  QueryRun,
  RunStatus,
  RunSummary,
  ScenarioId,
  TrailStep,
  TrailStepId,
} from '../types'
import type { AuthUser } from '../types'
import { RUN_STATUS } from '../../lib/runStatus'
import { EXAMPLE_QUESTIONS, SCHEMA } from './schemaData'
import { auditLog } from './auditStore'
import { mockAuthService } from './mockAuthService'
import {
  DEMO_SCENARIOS,
  GUESS_NOTE,
  SCENARIOS,
  rejectOutcome,
  scenarioForQuestion,
  type ScenarioOutcome,
} from './scenarios'

// All data lives in memory and resets on page reload. A real backend persists it per user.

const STEP_MS = 900
const LATENCY_MS = 250

const ORDER: TrailStepId[] = ['generated', 'validated', 'approved', 'executed']
const RUNNING_TEXT: Record<TrailStepId, string> = {
  generated: 'Drafting SQL…',
  validated: 'Checking SQL against safety rules…',
  approved: 'Sending for review…',
  executed: 'Running read-only…',
}

interface Stored {
  run: QueryRun
  scenario: ScenarioId
}

const store = new Map<string, Stored>()
const listeners = new Set<(run: QueryRun) => void>()
let failNextContact = false

const wait = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException('Aborted', 'AbortError'))
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        reject(new DOMException('Aborted', 'AbortError'))
      },
      { once: true },
    )
  })

const iso = (offsetMs = 0) => new Date(Date.now() + offsetMs).toISOString()
const uid = () => crypto.randomUUID()

function trailAt(final: TrailStep[], active: TrailStepId): TrailStep[] {
  const activeIndex = ORDER.indexOf(active)
  return final
    .filter((s) => s.id !== 'approved' || activeIndex >= 2)
    .map((s) => {
      const index = ORDER.indexOf(s.id)
      if (index < activeIndex) return s
      if (index === activeIndex)
        return { ...s, state: 'running', summary: RUNNING_TEXT[s.id], details: [] }
      return { ...s, state: 'pending', summary: 'Waiting', details: [] }
    })
}

const fieldsOf = ({
  status,
  finding,
  attempts,
  columns,
  rows,
  chart,
  noChartReason,
  blocked,
  error,
  approval,
  executionMs,
  trail,
}: ScenarioOutcome): Partial<QueryRun> => ({
  status,
  finding,
  attempts,
  columns,
  rows,
  chart,
  noChartReason,
  blocked,
  error,
  approval,
  executionMs,
  trail,
})

const ACTIONS: Record<RunStatus, string> = {
  running: 'Query started',
  success: 'Query executed',
  retried: 'Query executed after correction',
  awaiting_approval: 'Approval requested',
  rejected: 'Approval rejected',
  blocked: 'Query blocked by validation',
  failed: 'Query failed',
  timed_out: 'Query timed out',
  no_rows: 'Query executed',
  cancelled: 'Query cancelled',
}

function auditEntry(
  run: QueryRun,
  at: string,
  overrides: Partial<QueryAuditEntry> = {},
): QueryAuditEntry {
  const validation = run.trail.find((s) => s.id === 'validated')?.details ?? []
  return {
    kind: 'query',
    id: uid(),
    at,
    userId: run.askedById,
    userName: run.askedByName,
    question: run.question,
    action: ACTIONS[run.status],
    status: run.status,
    rowsReturned: run.rows ? run.rows.length : null,
    runId: run.id,
    validation,
    sql: run.attempts.at(-1)?.sql,
    durationMs: run.executionMs,
    note: run.error?.message ?? run.blocked?.explanation ?? run.approval?.reason,
    ...overrides,
  }
}

// ---- Seed data ------------------------------------------------------------------------

const PEOPLE = {
  analyst: { id: 'u-analyst', name: 'Alex Analyst' },
  reviewer: { id: 'u-reviewer', name: 'Riley Reviewer' },
  sam: { id: 'u-sam', name: 'Sam Okafor' },
}

function seed(
  id: string,
  scenario: ScenarioId,
  who: { id: string; name: string },
  minutesAgo: number,
  mutate?: (run: QueryRun) => QueryRun,
) {
  const spec = SCENARIOS[scenario]
  const createdAt = iso(-minutesAgo * 60_000)
  let run: QueryRun = {
    id,
    question: spec.question,
    askedById: who.id,
    askedByName: who.name,
    createdAt,
    ...(fieldsOf(spec.build()) as Required<Pick<QueryRun, 'status' | 'attempts' | 'trail'>>),
  }
  if (mutate) run = mutate(run)
  store.set(id, { run, scenario })
  auditLog.push(auditEntry(run, iso(-minutesAgo * 60_000 + 4_000)))
  return run
}

function seedAll() {
  seed('seed-01', 'success', PEOPLE.reviewer, 2 * 24 * 60)
  seed('seed-02', 'success', PEOPLE.sam, 26 * 60)
  seed('seed-03', 'retried', PEOPLE.analyst, 3 * 60)
  seed('seed-04', 'blocked', PEOPLE.sam, 5 * 24 * 60)
  seed('seed-05', 'failed', PEOPLE.analyst, 4 * 24 * 60)
  seed('seed-06', 'timed_out', PEOPLE.sam, 6 * 24 * 60)
  seed('seed-07', 'no_rows', PEOPLE.analyst, 50)
  seed('seed-08', 'rejected', PEOPLE.sam, 8 * 24 * 60, (run) => ({
    ...run,
    approval: { ...run.approval!, decidedAt: iso(-8 * 24 * 60 * 60_000 + 30 * 60_000) },
  }))
  seed('seed-09', 'approval', PEOPLE.sam, 20)
  seed('seed-11', 'trend', PEOPLE.analyst, 5 * 60)
  seed('seed-12', 'single_value', PEOPLE.sam, 7 * 60)

  // An approved request: asked by the demo analyst, approved later by the reviewer.
  const approvedSpec = SCENARIOS.approval
  const askedAt = iso(-5 * 24 * 60 * 60_000)
  const decidedAt = iso(-5 * 24 * 60 * 60_000 + 40 * 60_000)
  const outcome = approvedSpec.afterApproval!(PEOPLE.reviewer.name)
  const approved: QueryRun = {
    id: 'seed-10',
    question: approvedSpec.question,
    askedById: PEOPLE.analyst.id,
    askedByName: PEOPLE.analyst.name,
    createdAt: askedAt,
    ...(fieldsOf(outcome) as Required<Pick<QueryRun, 'status' | 'attempts' | 'trail'>>),
    approval: {
      ...outcome.approval!,
      decision: 'approved',
      decidedBy: PEOPLE.reviewer.name,
      decidedAt,
    },
  }
  store.set(approved.id, { run: approved, scenario: 'approval' })
  auditLog.push(auditEntry({ ...approved, status: 'awaiting_approval', rows: undefined }, askedAt))
  auditLog.push(auditEntry(approved, decidedAt, { action: 'Approval granted, query executed' }))
}

seedAll()

// ---- Access helpers -------------------------------------------------------------------

async function requireUser(): Promise<AuthUser> {
  const user = await mockAuthService.getSession()
  if (!user) throw new ServiceError('You are not signed in.')
  return user
}

async function requireReviewer(): Promise<AuthUser> {
  const user = await requireUser()
  if (user.role !== 'reviewer') throw new ServiceError('Only reviewers can do this.')
  return user
}

const canSee = (user: AuthUser, run: QueryRun) =>
  user.role === 'reviewer' || (user.role === 'analyst' && run.askedById === user.id)

function toApproval(run: QueryRun): ApprovalRequest {
  const approval = run.approval!
  return {
    id: run.id,
    question: run.question,
    requestedById: run.askedById,
    requestedBy: run.askedByName,
    requestedAt: run.createdAt,
    sql: run.attempts.at(-1)?.sql ?? '',
    reason: approval.reason,
    estimate: approval.estimate,
    status: approval.decision ?? 'pending',
    decidedBy: approval.decidedBy,
    decidedAt: approval.decidedAt,
    rejectionReason: approval.rejectionReason,
  }
}

// ---- Service --------------------------------------------------------------------------

export const mockQueryService: QueryService = {
  exampleQuestions: EXAMPLE_QUESTIONS,
  demoScenarios: DEMO_SCENARIOS,

  setFailNextContact(fail) {
    failNextContact = fail
  },

  async submitQuestion(question, { runId, signal, scenario }, onUpdate) {
    const user = await requireUser()
    if (user.role === 'admin') {
      throw new ServiceError('Administrators do not run queries.')
    }
    const { spec, guessed } = scenario
      ? { spec: SCENARIOS[scenario], guessed: false }
      : scenarioForQuestion(question)
    const outcome = spec.build()

    let run: QueryRun = {
      id: runId,
      question,
      askedById: user.id,
      askedByName: user.name,
      createdAt: iso(),
      status: 'running',
      attempts: [],
      trail: trailAt(outcome.trail, 'generated'),
      demoNote: guessed ? GUESS_NOTE : undefined,
    }
    const emit = (patch: Partial<QueryRun>) => {
      run = { ...run, ...patch }
      store.set(runId, { run, scenario: spec.id })
      onUpdate(run)
    }
    const finish = () => {
      emit(fieldsOf(outcome))
      auditLog.unshift(auditEntry(run, iso()))
      return run
    }

    emit({})
    try {
      await wait(STEP_MS, signal)
      emit({ trail: trailAt(outcome.trail, 'validated'), attempts: outcome.attempts.slice(0, 1) })
      await wait(STEP_MS, signal)
      if (outcome.status === 'blocked') return finish()

      if (spec.needsApproval) {
        emit({ trail: trailAt(outcome.trail, 'approved') })
        await wait(STEP_MS, signal)
        return finish()
      }

      emit({ trail: trailAt(outcome.trail, 'executed') })
      await wait(spec.executeMs ?? STEP_MS * 1.4, signal)
      return finish()
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'AbortError')) throw error
      emit({
        status: 'cancelled',
        trail: run.trail.map((s) =>
          s.state === 'done' ? s : { ...s, state: 'skipped', summary: 'Cancelled', details: [] },
        ),
      })
      auditLog.unshift(auditEntry(run, iso()))
      return run
    }
  },

  async getRun(id) {
    const user = await requireUser()
    await wait(LATENCY_MS)
    const stored = store.get(id)
    return stored && canSee(user, stored.run) ? stored.run : null
  },

  async cancelRun(id) {
    await wait(LATENCY_MS)
    const stored = store.get(id)
    if (!stored) throw new ServiceError('Query not found.')
    const cancelled = { ...stored.run, status: 'cancelled' as const }
    store.set(id, { ...stored, run: cancelled })
    return cancelled
  },

  async listHistory(filter: HistoryFilter = {}) {
    const user = await requireUser()
    await wait(LATENCY_MS)
    const search = filter.search?.trim().toLowerCase() ?? ''
    return [...store.values()]
      .map((s) => s.run)
      .filter((run) => canSee(user, run))
      .filter((run) => !filter.status || filter.status === 'all' || run.status === filter.status)
      .filter(
        (run) =>
          !search ||
          run.question.toLowerCase().includes(search) ||
          RUN_STATUS[run.status].label.toLowerCase().includes(search),
      )
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
      .map<RunSummary>((run) => ({
        id: run.id,
        question: run.question,
        askedByName: run.askedByName,
        createdAt: run.createdAt,
        status: run.status,
        rowCount: run.rows ? run.rows.length : null,
      }))
  },

  async getSchema() {
    await requireUser()
    await wait(LATENCY_MS)
    return SCHEMA
  },

  async listAudit() {
    const user = await requireUser()
    if (user.role !== 'reviewer' && user.role !== 'admin') {
      throw new ServiceError('You do not have access to the audit log.')
    }
    await wait(LATENCY_MS)
    // Reviewers see query activity. Account administration is for administrators only.
    return auditLog
      .filter((entry) => user.role === 'admin' || entry.kind === 'query')
      .sort((a, b) => b.at.localeCompare(a.at))
  },

  async listApprovals() {
    await requireReviewer()
    await wait(LATENCY_MS)
    return [...store.values()]
      .map((s) => s.run)
      .filter((run) => run.approval)
      .map(toApproval)
      .sort((a, b) => {
        if ((a.status === 'pending') !== (b.status === 'pending'))
          return a.status === 'pending' ? -1 : 1
        return b.requestedAt.localeCompare(a.requestedAt)
      })
  },

  async decideApproval(id: string, decision: ApprovalDecision) {
    const reviewer = await requireReviewer()
    await wait(600)
    const stored = store.get(id)
    if (!stored || stored.run.status !== 'awaiting_approval') {
      throw new ServiceError('This request is no longer waiting for approval.')
    }
    if (stored.run.askedById === reviewer.id) {
      throw new ServiceError('You cannot review your own request.')
    }

    const spec = SCENARIOS[stored.scenario]
    const at = iso()
    let outcome: ScenarioOutcome
    if (decision.approve) {
      outcome = spec.afterApproval!(reviewer.name)
    } else {
      outcome = rejectOutcome(spec.build(), reviewer.name, decision.reason)
    }
    const next: QueryRun = {
      ...stored.run,
      ...fieldsOf(outcome),
      approval: {
        ...stored.run.approval!,
        decision: decision.approve ? 'approved' : 'rejected',
        decidedBy: reviewer.name,
        decidedAt: at,
        rejectionReason: decision.approve ? undefined : decision.reason,
      },
    }
    store.set(id, { run: next, scenario: stored.scenario })
    auditLog.unshift(
      auditEntry(next, at, {
        action: decision.approve ? 'Approval granted, query executed' : 'Approval rejected',
        note: decision.approve ? `Approved by ${reviewer.name}` : decision.reason,
      }),
    )
    listeners.forEach((listener) => listener(next))
    return toApproval(next)
  },

  subscribe(listener) {
    listeners.add(listener)
    return () => listeners.delete(listener)
  },

  async sendContactMessage(message: ContactMessage) {
    void message
    await wait(900)
    if (failNextContact) {
      failNextContact = false
      throw new ServiceError('The message could not be sent.')
    }
  },
}
