import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useBlocker } from 'react-router-dom'
import { LogOut, Save } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { usePreferences } from '../../app/usePreferences'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { RoleBadge } from '../../components/ui/RoleBadge'
import { SecretField } from '../../components/ui/SecretField'
import { SelectField } from '../../components/ui/SelectField'
import { TextField } from '../../components/ui/TextField'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { useSignOut } from '../../hooks/useSignOut'
import { DATE_FORMATS, TIME_ZONES, formatDateTimeWith, zoneLabel } from '../../lib/dateFormat'
import { profileService } from '../../services'
import { ProfileError } from '../../services/profileService'
import type { DateFormatId, UserProfile } from '../../services/types'

const MIN_PASSWORD_LENGTH = 12
// A fixed moment so the preview is stable and shows how the time zone shifts the clock.
const SAMPLE_ISO = '2026-12-16T18:04:00Z'

type SaveStatus = 'idle' | 'saving' | 'saved' | 'error'

function validateName(value: string): string | null {
  const length = value.trim().length
  if (length < 2) return 'Enter at least 2 characters.'
  if (length > 60) return 'Use 60 characters or fewer.'
  return null
}

export function SettingsPage() {
  usePageTitle('Profile settings')
  const load = useCallback(() => profileService.getProfile(), [])
  const { state, reload } = useAsyncData(load)

  return (
    <Page narrow>
      <PageHeader
        title="Profile settings"
        description="Your name, how dates are shown, and your password."
      />
      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading your settings…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="Your settings could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}
      {state.status === 'ready' && <SettingsContent profile={state.data} />}
    </Page>
  )
}

function SettingsContent({ profile }: { profile: UserProfile }) {
  const { refreshSession } = useAuth()
  const { setPreferences } = usePreferences()
  const signOut = useSignOut()

  // Profile and preferences
  const [saved, setSaved] = useState(profile)
  const [name, setName] = useState(profile.displayName)
  const [timeZone, setTimeZone] = useState(profile.preferences.timeZone)
  const [dateFormat, setDateFormat] = useState<DateFormatId>(profile.preferences.dateFormat)
  const [nameTouched, setNameTouched] = useState(false)
  const [nameServerError, setNameServerError] = useState<string | null>(null)
  const [profileStatus, setProfileStatus] = useState<SaveStatus>('idle')

  // Password change. These values are only compared by the service and never stored or logged.
  const [currentPw, setCurrentPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [confirmPw, setConfirmPw] = useState('')
  const [pwTouched, setPwTouched] = useState({ current: false, next: false, confirm: false })
  const [currentServerError, setCurrentServerError] = useState<string | null>(null)
  const [newServerError, setNewServerError] = useState<string | null>(null)
  const [pwStatus, setPwStatus] = useState<SaveStatus>('idle')
  const [visiblePwField, setVisiblePwField] = useState<string | null>(null)
  const togglePwField = (id: string) => setVisiblePwField((prev) => (prev === id ? null : id))

  const [confirmSignOut, setConfirmSignOut] = useState(false)
  const leaving = useRef(false)
  const signOutButton = useRef<HTMLButtonElement>(null)

  const profileDirty =
    name.trim() !== saved.displayName ||
    timeZone !== saved.preferences.timeZone ||
    dateFormat !== saved.preferences.dateFormat
  const dirty = profileDirty || currentPw !== '' || newPw !== '' || confirmPw !== ''

  // Warn before leaving the app (reload, close tab) and before navigating inside it.
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !leaving.current && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const nameError = nameServerError ?? (nameTouched ? validateName(name) : null)

  function edited() {
    if (profileStatus === 'saved' || profileStatus === 'error') setProfileStatus('idle')
  }

  async function handleSaveProfile(event: FormEvent) {
    event.preventDefault()
    setNameTouched(true)
    if (validateName(name)) return document.getElementById('display-name')?.focus()

    setProfileStatus('saving')
    setNameServerError(null)
    try {
      const updated = await profileService.updateProfile({
        displayName: name.trim(),
        preferences: { timeZone, dateFormat },
      })
      setSaved(updated)
      setName(updated.displayName)
      setPreferences(updated.preferences)
      await refreshSession()
      setProfileStatus('saved')
    } catch (error) {
      if (error instanceof ProfileError && error.code === 'invalid_name') {
        setNameServerError(error.message)
        setProfileStatus('idle')
      } else {
        setProfileStatus('error')
      }
    }
  }

  function discardProfileChanges() {
    setName(saved.displayName)
    setTimeZone(saved.preferences.timeZone)
    setDateFormat(saved.preferences.dateFormat)
    setNameTouched(false)
    setNameServerError(null)
    setProfileStatus('idle')
  }

  const currentError =
    currentServerError ?? (pwTouched.current && !currentPw ? 'Enter your current password.' : null)
  const newError =
    newServerError ??
    (pwTouched.next
      ? newPw.length < MIN_PASSWORD_LENGTH
        ? `Use at least ${MIN_PASSWORD_LENGTH} characters.`
        : newPw === currentPw
          ? 'Choose a password that is different from your current one.'
          : null
      : null)
  const confirmError =
    pwTouched.confirm && confirmPw !== newPw ? 'The two new passwords do not match.' : null

  async function handleChangePassword(event: FormEvent) {
    event.preventDefault()
    setPwTouched({ current: true, next: true, confirm: true })
    setPwStatus('idle')
    const invalid =
      !currentPw || newPw.length < MIN_PASSWORD_LENGTH || newPw === currentPw || confirmPw !== newPw
    if (invalid) {
      const first = !currentPw
        ? 'current-password'
        : newPw.length < MIN_PASSWORD_LENGTH || newPw === currentPw
          ? 'new-password'
          : 'confirm-password'
      return document.getElementById(first)?.focus()
    }

    setPwStatus('saving')
    try {
      await profileService.changePassword({ currentPassword: currentPw, newPassword: newPw })
      setCurrentPw('')
      setNewPw('')
      setConfirmPw('')
      setPwTouched({ current: false, next: false, confirm: false })
      setPwStatus('saved')
    } catch (error) {
      if (error instanceof ProfileError && error.code === 'wrong_current_password') {
        setCurrentServerError(error.message)
        setCurrentPw('')
        setPwStatus('idle')
        setTimeout(() => document.getElementById('current-password')?.focus(), 0)
      } else if (error instanceof ProfileError) {
        setNewServerError(error.message)
        setPwStatus('idle')
      } else {
        setPwStatus('error')
      }
    }
  }

  function startSignOut() {
    if (dirty) return setConfirmSignOut(true)
    leaving.current = true
    void signOut()
  }

  const preview = formatDateTimeWith(SAMPLE_ISO, { timeZone, dateFormat })
  const previewZone = zoneLabel(SAMPLE_ISO, { timeZone, dateFormat })

  return (
    <div className="space-y-10">
      <form noValidate onSubmit={handleSaveProfile} className="space-y-5">
        <h2 className="text-xl font-semibold">Profile and preferences</h2>

        <dl className="divide-y divide-sage border-y border-sage">
          <div className="flex flex-wrap items-center justify-between gap-2 py-3">
            <dt className="text-ink-soft">Email</dt>
            <dd className="break-all font-medium">{saved.email}</dd>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 py-3">
            <dt className="text-ink-soft">Role</dt>
            <dd>
              <RoleBadge role={saved.role} />
            </dd>
          </div>
        </dl>
        <p className="text-sm text-ink-soft">
          Your email and role are set by an administrator and cannot be changed here.
        </p>

        <TextField
          id="display-name"
          label="Display name"
          autoComplete="name"
          value={name}
          error={nameError}
          hint="Shown in the navbar and next to your questions."
          onChange={(event) => {
            setName(event.target.value)
            setNameServerError(null)
            edited()
          }}
          onBlur={() => setNameTouched(true)}
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            id="time-zone"
            label="Time zone"
            value={timeZone}
            onChange={(event) => {
              setTimeZone(event.target.value)
              edited()
            }}
          >
            {TIME_ZONES.map((zone) => (
              <option key={zone.value} value={zone.value}>
                {zone.label}
              </option>
            ))}
          </SelectField>
          <SelectField
            id="date-format"
            label="Date format"
            value={dateFormat}
            onChange={(event) => {
              setDateFormat(event.target.value as DateFormatId)
              edited()
            }}
          >
            {DATE_FORMATS.map((format) => (
              <option key={format.value} value={format.value}>
                {format.label}
              </option>
            ))}
          </SelectField>
        </div>
        <p className="text-sm text-ink-soft">
          Example: {preview} ({previewZone}). This applies to History, Audit log, Approvals and
          answer timestamps.
        </p>

        {profileStatus === 'saved' && <Alert tone="success" title="Settings saved" />}
        {profileStatus === 'error' && (
          <Alert tone="error" title="Your settings could not be saved" role="alert">
            Your changes are still here. Try saving again.
          </Alert>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            type="submit"
            loading={profileStatus === 'saving'}
            disabled={!profileDirty && profileStatus !== 'error'}
            icon={<Save aria-hidden="true" className="size-5" />}
          >
            {profileStatus === 'saving' ? 'Saving…' : 'Save changes'}
          </Button>
          {profileDirty && (
            <Button
              variant="secondary"
              onClick={discardProfileChanges}
              disabled={profileStatus === 'saving'}
            >
              Discard changes
            </Button>
          )}
          {profileDirty && <p className="text-sm text-ink-soft">You have unsaved changes.</p>}
        </div>
        <p className="text-sm text-ink-soft">
          Your preferences (time zone and date format) are saved in this browser only.
        </p>
      </form>

      <form
        noValidate
        onSubmit={handleChangePassword}
        className="space-y-4 border-t border-sage pt-8"
      >
        <h2 className="text-xl font-semibold">Change password</h2>

        <SecretField
          id="current-password"
          label="Current password"
          autoComplete="current-password"
          value={currentPw}
          error={currentError}
          onChange={(value) => {
            setCurrentPw(value)
            setCurrentServerError(null)
            setPwStatus('idle')
          }}
          onBlur={() => setPwTouched((value) => ({ ...value, current: true }))}
          visibleField={visiblePwField}
          onToggle={togglePwField}
        />
        <SecretField
          id="new-password"
          label="New password"
          autoComplete="new-password"
          value={newPw}
          error={newError}
          onChange={(value) => {
            setNewPw(value)
            setNewServerError(null)
            setPwStatus('idle')
          }}
          onBlur={() => setPwTouched((value) => ({ ...value, next: true }))}
          visibleField={visiblePwField}
          onToggle={togglePwField}
        />
        <p className="-mt-2 text-sm text-ink-soft">
          At least {MIN_PASSWORD_LENGTH} characters, different from your current password.
        </p>
        <SecretField
          id="confirm-password"
          label="Confirm new password"
          autoComplete="new-password"
          value={confirmPw}
          error={confirmError}
          onChange={(value) => {
            setConfirmPw(value)
            setPwStatus('idle')
          }}
          onBlur={() => setPwTouched((value) => ({ ...value, confirm: true }))}
          visibleField={visiblePwField}
          onToggle={togglePwField}
        />

        {pwStatus === 'saved' && (
          <Alert tone="success" title="Password changed" />
        )}
        {pwStatus === 'error' && (
          <Alert tone="error" title="The password could not be changed" role="alert">
            Something went wrong. Check your entries and try again.
          </Alert>
        )}

        <Button type="submit" loading={pwStatus === 'saving'}>
          {pwStatus === 'saving' ? 'Changing…' : 'Change password'}
        </Button>
      </form>

      <section aria-labelledby="session-heading" className="border-t border-sage pt-8">
        <h2 id="session-heading" className="text-xl font-semibold">
          Session
        </h2>
        <p className="mt-2 text-ink-soft">
          You are signed in as {saved.displayName}. Your session lasts 30 minutes.
        </p>
        <Button
          ref={signOutButton}
          variant="secondary"
          className="mt-4"
          icon={<LogOut aria-hidden="true" className="size-5" />}
          onClick={startSignOut}
        >
          Sign out
        </Button>
      </section>

      <ConfirmDialog
        open={blocker.state === 'blocked'}
        title="Leave without saving?"
        tone="danger"
        confirmLabel="Leave and discard"
        cancelLabel="Stay on this page"
        onConfirm={() => blocker.state === 'blocked' && blocker.proceed()}
        onCancel={() => blocker.state === 'blocked' && blocker.reset()}
      >
        You have unsaved changes on this page. If you leave now they will be lost.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmSignOut}
        title="Sign out without saving?"
        tone="danger"
        confirmLabel="Sign out and discard"
        cancelLabel="Stay signed in"
        returnFocusRef={signOutButton}
        onConfirm={() => {
          leaving.current = true
          setConfirmSignOut(false)
          void signOut()
        }}
        onCancel={() => setConfirmSignOut(false)}
      >
        You have unsaved changes. Signing out will discard them.
      </ConfirmDialog>
    </div>
  )
}
