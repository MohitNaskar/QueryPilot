import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { DEFAULT_PREFERENCES, formatDateTimeWith } from '../lib/dateFormat'
import { profileService } from '../services'
import type { Preferences } from '../services/types'
import { PreferencesContext, type PreferencesContextValue } from './preferencesContext'
import { useAuth } from './useAuth'

/** Loads the signed-in user's preferences. Mount with a per-user `key` so they reset on change. */
export function PreferencesProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const userId = user?.id
  const [preferences, setPreferences] = useState<Preferences>(DEFAULT_PREFERENCES)

  useEffect(() => {
    if (!userId) return
    let active = true
    profileService.getProfile().then(
      (profile) => {
        if (active) setPreferences(profile.preferences)
      },
      () => {
        // Defaults are fine if the profile cannot be loaded.
      },
    )
    return () => {
      active = false
    }
  }, [userId])

  const formatDateTime = useCallback(
    (iso: string) => formatDateTimeWith(iso, preferences),
    [preferences],
  )

  const value = useMemo<PreferencesContextValue>(
    () => ({ preferences, setPreferences, formatDateTime }),
    [preferences, formatDateTime],
  )

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>
}
