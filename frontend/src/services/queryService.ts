import type {
  ApprovalDecision,
  ApprovalRequest,
  AuditEntry,
  ContactMessage,
  HistoryFilter,
  QueryRun,
  RunSummary,
  ScenarioId,
  ScenarioInfo,
  SchemaMetadata,
} from './types'

export interface SubmitOptions {
  /** Client-generated id so the caller can cancel before the first response. */
  runId: string
  signal?: AbortSignal
  /** Demo only: force a specific outcome instead of guessing from the question. */
  scenario?: ScenarioId
}

/**
 * Contract for everything the UI needs from the backend. The mock implementation can be
 * replaced by a FastAPI client without changing any component.
 *
 * The frontend is never a security boundary: the backend must validate every SQL statement,
 * enforce read-only access and check the caller's role and data ownership on every request.
 */
export interface QueryService {
  /** Runs a question. Calls `onUpdate` as the run moves through the trail. */
  submitQuestion(
    question: string,
    options: SubmitOptions,
    onUpdate: (run: QueryRun) => void,
  ): Promise<QueryRun>
  getRun(id: string): Promise<QueryRun | null>
  /** Cancel a running or awaiting-approval query. No-op if already terminal. */
  cancelRun(id: string): Promise<QueryRun>
  listHistory(filter?: HistoryFilter): Promise<RunSummary[]>
  getSchema(): Promise<SchemaMetadata>
  listAudit(): Promise<AuditEntry[]>
  listApprovals(): Promise<ApprovalRequest[]>
  decideApproval(id: string, decision: ApprovalDecision): Promise<ApprovalRequest>
  /** Notifies about runs changed elsewhere (e.g. a reviewer decision). Returns unsubscribe. */
  subscribe(listener: (run: QueryRun) => void): () => void
  sendContactMessage(message: ContactMessage): Promise<void>

  exampleQuestions: readonly string[]

  /** Demo-only extras. Absent on a real implementation. */
  demoScenarios?: readonly ScenarioInfo[]
  setFailNextContact?(fail: boolean): void
}

export class ServiceError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ServiceError'
  }
}
