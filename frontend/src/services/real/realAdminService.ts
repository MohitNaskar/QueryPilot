import { AdminError, type AdminService, type ApprovableRole } from '../adminService'
import type { Role, UserAccount } from '../types'
import { ApiError, api } from '../api'

interface UserAdminRaw {
  id: number
  name: string
  email: string
  role: string | null
  status: string
  requestedAt: string
  reason: string
  decidedBy?: string | null
  decidedAt?: string | null
  rejectionReason?: string | null
  deactivatedAt?: string | null
}

function mapAccount(raw: UserAdminRaw): UserAccount {
  return {
    id: String(raw.id),
    name: raw.name,
    email: raw.email,
    role: (raw.role ?? null) as Role | null,
    status: raw.status as UserAccount['status'],
    requestedAt: raw.requestedAt,
    reason: raw.reason,
    decidedBy: raw.decidedBy ?? undefined,
    decidedAt: raw.decidedAt ?? undefined,
    rejectionReason: raw.rejectionReason ?? undefined,
    deactivatedAt: raw.deactivatedAt ?? undefined,
  }
}

function handleError(err: unknown): never {
  if (err instanceof ApiError) {
    const detail = err.detail.toLowerCase()
    if (err.status === 403 && detail.includes('own role')) throw new AdminError('self_role_change', err.detail)
    if (err.status === 403 && detail.includes('last')) throw new AdminError('last_admin', err.detail)
    if (err.status === 403 && detail.includes('own account')) throw new AdminError('self_role_change', err.detail)
    if (err.status === 404) throw new AdminError('not_found', err.detail)
    if (err.status === 422) throw new AdminError('invalid_reason', err.detail)
  }
  throw err
}

export const realAdminService: AdminService = {
  async listAccounts(): Promise<UserAccount[]> {
    const raw = await api.get<UserAdminRaw[]>('/admin/users')
    return raw.map(mapAccount)
  },

  async approve(id: string, role: ApprovableRole): Promise<UserAccount> {
    try {
      const raw = await api.post<UserAdminRaw>(`/admin/users/${id}/approve`, { role })
      return mapAccount(raw)
    } catch (err) { handleError(err) }
  },

  async reject(id: string, reason: string): Promise<UserAccount> {
    try {
      const raw = await api.post<UserAdminRaw>(`/admin/users/${id}/reject`, { reason })
      return mapAccount(raw)
    } catch (err) { handleError(err) }
  },

  async changeRole(id: string, role: Role): Promise<UserAccount> {
    try {
      const raw = await api.patch<UserAdminRaw>(`/admin/users/${id}/role`, { role })
      return mapAccount(raw)
    } catch (err) { handleError(err) }
  },

  async deactivate(id: string): Promise<UserAccount> {
    try {
      const raw = await api.post<UserAdminRaw>(`/admin/users/${id}/deactivate`, {})
      return mapAccount(raw)
    } catch (err) { handleError(err) }
  },

  async reactivate(id: string): Promise<UserAccount> {
    try {
      const raw = await api.post<UserAdminRaw>(`/admin/users/${id}/reactivate`, {})
      return mapAccount(raw)
    } catch (err) { handleError(err) }
  },
}
