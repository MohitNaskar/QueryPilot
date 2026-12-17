import { createContext } from 'react'
import type { Preferences } from '../services/types'

export interface PreferencesContextValue {
  preferences: Preferences
  /** Applies saved preferences immediately across the app. */
  setPreferences: (preferences: Preferences) => void
  /** Formats an ISO timestamp using the signed-in user's time zone and date format. */
  formatDateTime: (iso: string) => string
}

export const PreferencesContext = createContext<PreferencesContextValue | null>(null)
