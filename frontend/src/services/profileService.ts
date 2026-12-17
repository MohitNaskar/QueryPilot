import type { PasswordChange, ProfileUpdate, UserProfile } from './types'

export type ProfileErrorCode = 'wrong_current_password' | 'weak_password' | 'invalid_name'

/** A problem with what the user entered, as opposed to a service failure. */
export class ProfileError extends Error {
  code: ProfileErrorCode

  constructor(code: ProfileErrorCode, message: string) {
    super(message)
    this.name = 'ProfileError'
    this.code = code
  }
}

/**
 * Contract for the signed-in user's own profile. A FastAPI client can replace the mock.
 * The server must take the user from the session, never from the request, must ignore any
 * email or role in the payload, and must hash and rate-limit password changes.
 */
export interface ProfileService {
  getProfile(): Promise<UserProfile>
  /** Rejects with ProfileError for invalid input and ServiceError when saving fails. */
  updateProfile(update: ProfileUpdate): Promise<UserProfile>
  /** Rejects with ProfileError('wrong_current_password' | 'weak_password'). */
  changePassword(change: PasswordChange): Promise<void>

  /** Demo-only extras. Absent on a real implementation. */
  setFailNextSave?(fail: boolean): void
}
