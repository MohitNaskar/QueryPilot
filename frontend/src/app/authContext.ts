import { createContext } from 'react'
import type { AuthUser, DemoAccount, SignInRequest } from '../services/types'

export type SessionEndReason = 'expired' | 'signed-out'

export interface AuthContextValue {
  status: 'loading' | 'ready'
  user: AuthUser | null
  /** Why the last session ended, until the next successful sign-in. */
  endedReason: SessionEndReason | null
  demoAccounts: readonly DemoAccount[]
  signIn: (request: SignInRequest) => Promise<AuthUser>
  signOut: () => Promise<void>
  /** Re-reads the session, for example after the display name changed. */
  refreshSession: () => Promise<void>
  /** Demo only: forces the mock session to expire immediately. */
  simulateSessionExpiry: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)
