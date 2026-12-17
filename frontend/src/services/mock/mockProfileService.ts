import { ServiceError } from '../queryService'
import { ProfileError, type ProfileService } from '../profileService'
import type { DateFormatId, Preferences, UserProfile } from '../types'
import { findById, renameAccount, verifyPassword } from './accountStore'
import { mockAuthService } from './mockAuthService'

// Preferences are not secret, so the mock keeps them in localStorage per user. Passwords are
// only compared and then dropped: they are never stored, logged or kept in state here.

const DATE_FORMATS: readonly DateFormatId[] = ['medium', 'iso', 'dmy', 'mdy']
const DEFAULTS: Preferences = { timeZone: 'browser', dateFormat: 'medium' }
const LATENCY_MS = 600
const MIN_PASSWORD_LENGTH = 12

let failNextSave = false

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))
const storageKey = (userId: string) => `querypilot.demo-preferences.${userId}`

function readPreferences(userId: string): Preferences {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    const parsed = raw ? (JSON.parse(raw) as Partial<Preferences>) : {}
    return {
      timeZone: typeof parsed.timeZone === 'string' ? parsed.timeZone : DEFAULTS.timeZone,
      dateFormat: DATE_FORMATS.includes(parsed.dateFormat as DateFormatId)
        ? (parsed.dateFormat as DateFormatId)
        : DEFAULTS.dateFormat,
    }
  } catch {
    return DEFAULTS
  }
}

async function requireUser() {
  const user = await mockAuthService.getSession()
  if (!user) throw new ServiceError('You are not signed in.')
  return user
}

export const mockProfileService: ProfileService = {
  setFailNextSave(fail) {
    failNextSave = fail
  },

  async getProfile() {
    const user = await requireUser()
    await wait(250)
    return {
      id: user.id,
      email: user.email,
      role: user.role,
      displayName: user.name,
      preferences: readPreferences(user.id),
    }
  },

  async updateProfile(update) {
    const user = await requireUser()
    await wait(LATENCY_MS)
    if (failNextSave) {
      failNextSave = false
      throw new ServiceError('The settings could not be saved.')
    }

    // Only these fields are read. Anything else a caller sends (such as a role) is ignored.
    const displayName = update.displayName.trim()
    if (displayName.length < 2 || displayName.length > 60) {
      throw new ProfileError('invalid_name', 'Use between 2 and 60 characters.')
    }
    const preferences: Preferences = {
      timeZone: update.preferences.timeZone,
      dateFormat: DATE_FORMATS.includes(update.preferences.dateFormat)
        ? update.preferences.dateFormat
        : DEFAULTS.dateFormat,
    }

    renameAccount(user.id, displayName)
    localStorage.setItem(storageKey(user.id), JSON.stringify(preferences))
    const profile: UserProfile = {
      id: user.id,
      email: user.email,
      role: user.role,
      displayName,
      preferences,
    }
    return profile
  },

  async changePassword({ currentPassword, newPassword }) {
    const user = await requireUser()
    await wait(LATENCY_MS + 200)
    if (failNextSave) {
      failNextSave = false
      throw new ServiceError('The password could not be changed.')
    }
    // The current password is compared with the account's credential and then dropped.
    const account = findById(user.id)
    if (!account || !(await verifyPassword(account, currentPassword))) {
      throw new ProfileError('wrong_current_password', 'The current password is incorrect.')
    }
    if (newPassword.length < MIN_PASSWORD_LENGTH || newPassword === currentPassword) {
      throw new ProfileError(
        'weak_password',
        'Choose a different password of 12 or more characters.',
      )
    }
    // Nothing is saved: the demo password stays the same.
  },
}
