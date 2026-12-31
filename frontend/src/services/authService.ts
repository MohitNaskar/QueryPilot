import type { AuthUser, DemoAccount, SignInRequest, SignUpRequest } from './types'

export type AuthErrorCode =
  | 'invalid_credentials'
  | 'account_pending'
  | 'account_rejected'
  | 'account_deactivated'
  | 'unavailable'

export class AuthError extends Error {
  code: AuthErrorCode
  /** Extra context for the user, such as the reason an access request was rejected. */
  detail?: string

  constructor(code: AuthErrorCode, message: string, detail?: string) {
    super(message)
    this.name = 'AuthError'
    this.code = code
    this.detail = detail
  }
}

/**
 * Contract for authentication. The mock implementation can be replaced by a FastAPI client
 * (session cookie set by the server) without changing any component.
 * The frontend is never a security boundary: the backend must authenticate and authorise
 * every request.
 */
export interface AuthService {
  /** Resolves the current user, or null when signed out, expired or no longer active. */
  getSession(): Promise<AuthUser | null>
  /**
   * Rejects with AuthError('invalid_credentials') for any wrong email or password. Only after
   * correct credentials may it reveal 'account_pending', 'account_rejected' or
   * 'account_deactivated'. None of those create a session.
   */
  signIn(request: SignInRequest): Promise<AuthUser>
  signOut(): Promise<void>
  /**
   * Files an access request. The account starts as pending with no role. It resolves the same
   * way whether or not the email is already registered, so it does not reveal who has an account.
   */
  signUp(request: SignUpRequest): Promise<void>

  /**
   * Requests a password reset link. Always resolves (even for unknown emails) to avoid enumeration.
   */
  requestPasswordReset?(email: string): Promise<void>

  /**
   * Exchanges a raw reset token for a new password. Rejects if the token is expired or already used.
   */
  resetPassword?(token: string, newPassword: string): Promise<void>

  /** Demo-only extras. Absent on a real implementation. */
  demoAccounts?: readonly DemoAccount[]
  expireSession?(): void
}
