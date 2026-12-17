import type { AccountAuditEntry, AuditEntry } from '../types'

/** One audit trail shared by queries and account administration. In memory only. */
export const auditLog: AuditEntry[] = []

export function recordAccountAudit(entry: Omit<AccountAuditEntry, 'id' | 'kind'>) {
  auditLog.unshift({ ...entry, id: crypto.randomUUID(), kind: 'account' })
}
