import { AuthError, type AuthService } from '../authService'
import type { AuthUser } from '../types'
import { ApiError, api } from '../api'

interface AuthRaw {
  id: number
  name: string
  email: string
  role: string | null
  status: string
}

function mapUser(raw: AuthRaw): AuthUser {
  return {
    id: String(raw.id),
    name: raw.name,
    email: raw.email,
    role: raw.role as AuthUser['role'],
  }
}

export const realAuthService: AuthService = {
  async getSession(): Promise<AuthUser | null> {
    const raw = await api.getOrNull<AuthRaw>('/auth/me')
    if (raw) {
      if (raw.status !== 'active') return null
      return mapUser(raw)
    }
    // Access token missing or expired — try silent renewal with the refresh cookie.
    // The refresh cookie is scoped to /auth/refresh so it was not sent with /auth/me above.
    const refreshed = await api.postOrNull<AuthRaw>('/auth/refresh')
    if (!refreshed || refreshed.status !== 'active') return null
    return mapUser(refreshed)
  },

  async signIn({ email, password }): Promise<AuthUser> {
    try {
      const raw = await api.post<AuthRaw>('/auth/login', { email, password })
      return mapUser(raw)
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) throw new AuthError('invalid_credentials', err.detail)
        if (err.status === 403) {
          if (err.detail.includes('pending')) throw new AuthError('account_pending', err.detail)
          if (err.detail.includes('deactivated')) throw new AuthError('account_deactivated', err.detail)
          const reason = typeof err.body.rejection_reason === 'string' ? err.body.rejection_reason : undefined
          throw new AuthError('account_rejected', err.detail, reason)
        }
      }
      throw new AuthError('unavailable', 'The service is unavailable. Try again in a moment.')
    }
  },

  async signOut(): Promise<void> {
    await api.post('/auth/logout').catch(() => {
      // Best-effort: cookies are cleared on the server; ignore network errors.
    })
  },

  async signUp({ name, email, password, reason }): Promise<void> {
    // 409 (email exists) resolves silently: we do not reveal who has an account.
    await api.post('/auth/signup', { name, email, password, reason }).catch((err) => {
      if (err instanceof ApiError && err.status === 409) return
      throw err
    })
  },

  async requestPasswordReset(email: string): Promise<void> {
    await api.post('/auth/forgot-password', { email })
  },

  async resetPassword(token: string, newPassword: string): Promise<void> {
    await api.post('/auth/reset-password', { token, new_password: newPassword })
  },
}
