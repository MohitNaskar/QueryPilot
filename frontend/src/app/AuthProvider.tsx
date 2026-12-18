import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { authService } from '../services'
import type { AuthUser, SignInRequest } from '../services/types'
import { AuthContext, type AuthContextValue, type SessionEndReason } from './authContext'

const SESSION_CHECK_INTERVAL_MS = 30_000

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthContextValue['status']>('loading')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [endedReason, setEndedReason] = useState<SessionEndReason | null>(null)
  const userRef = useRef<AuthUser | null>(null)

  const applySession = useCallback((current: AuthUser | null) => {
    if (userRef.current && !current) setEndedReason('expired')
    userRef.current = current
    setUser(current)
    setStatus('ready')
  }, [])

  const refresh = useCallback(() => authService.getSession().then(applySession), [applySession])

  useEffect(() => {
    void refresh()
    const interval = setInterval(() => void refresh(), SESSION_CHECK_INTERVAL_MS)
    const onVisible = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    document.addEventListener('visibilitychange', onVisible)
    const onExpired = () => void refresh()
    window.addEventListener('auth:expired', onExpired)
    return () => {
      clearInterval(interval)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('auth:expired', onExpired)
    }
  }, [refresh])

  const signIn = useCallback(async (request: SignInRequest) => {
    const signedIn = await authService.signIn(request)
    userRef.current = signedIn
    setUser(signedIn)
    setEndedReason(null)
    return signedIn
  }, [])

  const signOut = useCallback(async () => {
    await authService.signOut()
    userRef.current = null
    setUser(null)
    setEndedReason('signed-out')
  }, [])

  const simulateSessionExpiry = useCallback(() => {
    authService.expireSession?.()
    void refresh()
  }, [refresh])

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      endedReason,
      demoAccounts: authService.demoAccounts ?? [],
      signIn,
      signOut,
      refreshSession: refresh,
      simulateSessionExpiry,
    }),
    [status, user, endedReason, signIn, signOut, refresh, simulateSessionExpiry],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
