import { ProfileError, type ProfileService } from '../profileService'
import { ServiceError } from '../queryService'
import type { Preferences, UserProfile } from '../types'
import { ApiError, api } from '../api'

const PREFS_KEY = (userId: string) => `qp:prefs:${userId}`

const DEFAULT_PREFERENCES: Preferences = { timeZone: 'browser', dateFormat: 'medium' }

function loadPrefs(userId: string): Preferences {
  try {
    const raw = localStorage.getItem(PREFS_KEY(userId))
    return raw ? (JSON.parse(raw) as Preferences) : DEFAULT_PREFERENCES
  } catch {
    return DEFAULT_PREFERENCES
  }
}

function savePrefs(userId: string, prefs: Preferences): void {
  localStorage.setItem(PREFS_KEY(userId), JSON.stringify(prefs))
}

interface AuthRaw { id: number; name: string; email: string; role: string; status: string }

export const realProfileService: ProfileService = {
  async getProfile(): Promise<UserProfile> {
    const raw = await api.get<AuthRaw>('/auth/me')
    const userId = String(raw.id)
    return {
      id: userId,
      email: raw.email,
      role: raw.role as UserProfile['role'],
      displayName: raw.name,
      preferences: loadPrefs(userId),
    }
  },

  async updateProfile({ displayName, preferences }): Promise<UserProfile> {
    try {
      const raw = await api.patch<AuthRaw>('/auth/me', { name: displayName })
      const userId = String(raw.id)
      savePrefs(userId, preferences)
      return {
        id: userId,
        email: raw.email,
        role: raw.role as UserProfile['role'],
        displayName: raw.name,
        preferences,
      }
    } catch (err) {
      if (err instanceof ApiError) throw new ServiceError(err.detail)
      throw err
    }
  },

  async changePassword({ currentPassword, newPassword }): Promise<void> {
    try {
      await api.post('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      })
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 400 && err.detail.toLowerCase().includes('incorrect'))
          throw new ProfileError('wrong_current_password', err.detail)
        if (err.status === 422)
          throw new ProfileError('weak_password', 'Password must be at least 10 characters with a letter and a digit.')
      }
      throw err
    }
  },
}
