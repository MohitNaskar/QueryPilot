import { ServiceError, type QueryService, type SubmitOptions } from '../queryService'
import type {
  ApprovalDecision,
  ApprovalInfo,
  ApprovalRequest,
  AuditEntry,
  CostEstimate,
  HistoryFilter,
  QueryRun,
  ResultColumn,
  RunSummary,
  SchemaMetadata,
  SqlAttempt,
  TrailStep,
} from '../types'
import { ApiError, api } from '../api'

// ---------------------------------------------------------------------------
// Raw shapes returned by the backend
// ---------------------------------------------------------------------------

interface CostRaw { rows_scanned: number; plan_cost: number; estimated_seconds: number }
interface ApprovalRaw { reason: string; estimate: CostRaw; status: string; decided_by: string | null; decided_at: string | null; rejection_reason: string | null }
interface AttemptRaw { sql: string; rewritten_sql: string | null; validation_errors: string[]; execution_error: string | null }
interface RunRaw {
  id: string; question: string; asked_by_id: string; asked_by_name: string; created_at: string
  status: string; finding: string | null; attempts: AttemptRaw[]
  columns: ResultColumn[] | null; rows: Record<string, unknown>[] | null
  chart: unknown | null; no_chart_reason: string | null
  trail: TrailStep[]; execution_ms: number | null
  approval: ApprovalRaw | null; blocked: { rule: string; explanation: string } | null
  error: { title: string; message: string } | null
}
interface SummaryRaw { id: string; question: string; asked_by_name: string; created_at: string; status: string; row_count: number | null }
interface ApprovalItemRaw { run_id: string; question: string; requested_by: string; requested_at: string; sql: string | null; reason: string; estimate: CostRaw; sensitive_columns: string[] }
interface AuditRaw { id: string; at: string; user_id: string; user_name: string; action: string; target_id: string | null; target_name: string | null; detail: string | null; meta: Record<string, unknown> | null }
interface HistoryResponseRaw { items: SummaryRaw[]; total: number }
interface ApprovalsResponseRaw { items: ApprovalItemRaw[] }
interface AuditResponseRaw { items: AuditRaw[] }

// ---------------------------------------------------------------------------
// Mapping helpers
// ---------------------------------------------------------------------------

function mapCost(r: CostRaw): CostEstimate {
  return { rowsScanned: r.rows_scanned, planCost: r.plan_cost, estimatedSeconds: r.estimated_seconds }
}

function mapApprovalInfo(r: ApprovalRaw): ApprovalInfo {
  return {
    reason: r.reason,
    estimate: mapCost(r.estimate),
    decision: r.status === 'pending' ? undefined : r.status as 'approved' | 'rejected',
    decidedBy: r.decided_by ?? undefined,
    decidedAt: r.decided_at ?? undefined,
    rejectionReason: r.rejection_reason ?? undefined,
  }
}

function mapAttempt(r: AttemptRaw): SqlAttempt {
  return {
    sql: r.rewritten_sql ?? r.sql,
    error: r.execution_error ?? r.validation_errors[0] ?? undefined,
  }
}

function mapRun(r: RunRaw): QueryRun {
  return {
    id: r.id,
    question: r.question,
    askedById: r.asked_by_id,
    askedByName: r.asked_by_name,
    createdAt: r.created_at,
    status: r.status as QueryRun['status'],
    finding: r.finding ?? undefined,
    attempts: r.attempts.map(mapAttempt),
    columns: r.columns ?? undefined,
    rows: r.rows as QueryRun['rows'] ?? undefined,
    chart: r.chart as QueryRun['chart'] ?? undefined,
    noChartReason: r.no_chart_reason ?? undefined,
    trail: r.trail,
    executionMs: r.execution_ms ?? undefined,
    approval: r.approval ? mapApprovalInfo(r.approval) : undefined,
    blocked: r.blocked ?? undefined,
    error: r.error ?? undefined,
  }
}

function mapSummary(r: SummaryRaw): RunSummary {
  return {
    id: r.id,
    question: r.question,
    askedByName: r.asked_by_name,
    createdAt: r.created_at,
    status: r.status as RunSummary['status'],
    rowCount: r.row_count,
  }
}

function mapApproval(r: ApprovalItemRaw): ApprovalRequest {
  return {
    id: r.run_id,
    question: r.question,
    requestedById: '',
    requestedBy: r.requested_by,
    requestedAt: r.requested_at,
    sql: r.sql ?? '',
    reason: r.reason,
    estimate: mapCost(r.estimate),
    status: 'pending',
  }
}

function mapAudit(r: AuditRaw): AuditEntry {
  const base = { id: r.id, at: r.at, userId: r.user_id, userName: r.user_name, action: r.action }
  if (r.action.startsWith('query.')) {
    const m = r.meta ?? {}
    return {
      ...base,
      kind: 'query',
      question: typeof m.question === 'string' ? m.question : '—',
      status: typeof m.status === 'string' ? m.status as QueryRun['status'] : 'success',
      rowsReturned: typeof m.row_count === 'number' ? m.row_count : null,
      runId: typeof m.run_id === 'string' ? m.run_id : '',
      validation: [],
      sql: typeof m.sql === 'string' ? m.sql : undefined,
      durationMs: typeof m.duration_ms === 'number' ? m.duration_ms : undefined,
    }
  }
  return {
    ...base,
    kind: 'account',
    target: { id: r.target_id ?? '', name: r.target_name ?? '', email: '' },
    detail: r.detail ?? '',
  }
}

// ---------------------------------------------------------------------------
// Terminal statuses: polling stops when any of these is reached
// ---------------------------------------------------------------------------

const TERMINAL = new Set(['success', 'retried', 'awaiting_approval', 'rejected', 'blocked', 'failed', 'timed_out', 'no_rows', 'cancelled'])

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve) => {
    if (signal?.aborted) { resolve(); return }
    const id = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => { clearTimeout(id); resolve() }, { once: true })
  })
}

// ---------------------------------------------------------------------------
// Service implementation
// ---------------------------------------------------------------------------

/** run_ids currently being polled: used by subscribe() to avoid double-polling */
const _polledIds = new Set<string>()
const _subscribeListeners = new Set<(run: QueryRun) => void>()

export const realQueryService: QueryService = {
  exampleQuestions: [
    'Which product category had the highest revenue growth over the last quarter?',
    'How has monthly revenue trended from April to September 2026?',
    'What was total completed revenue in Q3 2026?',
    'Who are our top 5 customers by lifetime spend, with their email addresses?',
  ] as const,

  async submitQuestion(question: string, { runId, signal }: SubmitOptions, onUpdate: (r: QueryRun) => void): Promise<QueryRun> {
    // runId is generated client-side but the backend assigns its own run_id; we use the
    // backend's id from the first response onwards.
    const res = await fetch(`${(import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'}/query/ask`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
      signal,
    })

    if (!res.ok) {
      const body = await res.json().catch(() => ({})) as Record<string, unknown>
      throw new ServiceError(typeof body.detail === 'string' ? body.detail : 'The question could not be submitted.')
    }

    const raw = await res.json() as RunRaw
    const run = mapRun(raw)
    onUpdate(run)

    if (res.status === 200 && TERMINAL.has(run.status)) return run

    // 202: agent is still running — poll until terminal
    _polledIds.add(run.id)
    try {
      let current = run
      while (!signal?.aborted && !TERMINAL.has(current.status)) {
        await sleep(2_000, signal)
        if (signal?.aborted) break
        const polled = await api.get<RunRaw>(`/query/${run.id}`).catch(() => null)
        if (polled) {
          current = mapRun(polled)
          onUpdate(current)
        }
      }
      return current
    } finally {
      _polledIds.delete(run.id)
    }
  },

  async getRun(id: string): Promise<QueryRun | null> {
    const raw = await api.getOrNull<RunRaw>(`/query/${id}`)
    return raw ? mapRun(raw) : null
  },

  async cancelRun(id: string): Promise<QueryRun> {
    const raw = await api.post<RunRaw>(`/query/${id}/cancel`)
    return mapRun(raw)
  },

  async listHistory(filter?: HistoryFilter): Promise<RunSummary[]> {
    const params = new URLSearchParams()
    if (filter?.search) params.set('search', filter.search)
    if (filter?.status && filter.status !== 'all') params.set('status', filter.status)
    const qs = params.toString() ? `?${params.toString()}` : ''
    const data = await api.get<HistoryResponseRaw>(`/query/history${qs}`)
    return data.items.map(mapSummary)
  },

  async getSchema(): Promise<SchemaMetadata> {
    return api.get<SchemaMetadata>('/schema')
  },

  async listAudit(): Promise<AuditEntry[]> {
    const data = await api.get<AuditResponseRaw>('/audit')
    return data.items.map(mapAudit)
  },

  async listApprovals(): Promise<ApprovalRequest[]> {
    try {
      const data = await api.get<ApprovalsResponseRaw>('/approvals')
      return data.items.map(mapApproval)
    } catch (err) {
      // 403 for non-reviewers — return empty list rather than crashing
      if (err instanceof ApiError && err.status === 403) return []
      throw err
    }
  },

  async decideApproval(id: string, decision: ApprovalDecision): Promise<ApprovalRequest> {
    if ('approve' in decision && decision.approve) {
      await api.post(`/approvals/${id}/approve`)
    } else {
      const d = decision as { approve: false; reason: string }
      await api.post(`/approvals/${id}/reject`, { reason: d.reason })
    }
    // Return value is ignored by the component (it calls reload() after); return a placeholder.
    return { id, status: 'approved', question: '', requestedById: '', requestedBy: '', requestedAt: '', sql: '', reason: '', estimate: { rowsScanned: 0, planCost: 0, estimatedSeconds: 0 } }
  },

  subscribe(listener: (run: QueryRun) => void): () => void {
    _subscribeListeners.add(listener)

    // Poll for new pending approvals every 10 s; notify subscribers when one arrives.
    let lastIds = new Set<string>()
    let timer: ReturnType<typeof setInterval> | null = null

    const poll = async () => {
      try {
        const data = await api.getOrNull<ApprovalsResponseRaw>('/approvals')
        if (!data) return
        const current = data.items.map(mapApproval)
        const newOnes = current.filter((a) => !lastIds.has(a.id))
        lastIds = new Set(current.map((a) => a.id))
        newOnes.forEach(() => _subscribeListeners.forEach((l) => l({ id: '', question: '', askedById: '', askedByName: '', createdAt: '', status: 'awaiting_approval', attempts: [], trail: [] })))
      } catch {
        // Network error or non-reviewer: ignore silently
      }
    }

    timer = setInterval(() => void poll(), 10_000)

    return () => {
      _subscribeListeners.delete(listener)
      if (timer !== null) clearInterval(timer)
    }
  },

  async sendContactMessage(): Promise<void> {
    // No backend endpoint. Logged for debugging in development only.
    if (import.meta.env.DEV) console.log('[QueryPilot] Contact form submission (no backend endpoint)')
  },
}
