import { useEffect, useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { KeyRound } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { SecretField } from '../../components/ui/SecretField'
import { usePageTitle } from '../../hooks/usePageTitle'
import { homePath } from '../../lib/access'
import { authService } from '../../services'

const MIN_PASSWORD_LENGTH = 12

function passwordStrength(value: string): 'weak' | 'fair' | 'strong' {
  if (value.length < 12) return 'weak'
  const hasUpper = /[A-Z]/.test(value)
  const hasLower = /[a-z]/.test(value)
  const hasDigit = /[0-9]/.test(value)
  const hasSpecial = /[^A-Za-z0-9]/.test(value)
  const score = [hasUpper, hasLower, hasDigit, hasSpecial].filter(Boolean).length
  if (value.length >= 16 && score >= 3) return 'strong'
  if (score >= 2) return 'fair'
  return 'weak'
}

function validateNewPassword(value: string): string | null {
  if (value.length < MIN_PASSWORD_LENGTH) return `Use at least ${MIN_PASSWORD_LENGTH} characters.`
  if (!/[a-zA-Z]/.test(value) || !/[0-9]/.test(value))
    return 'Must contain at least one letter and one digit.'
  return null
}

export function ResetPasswordPage() {
  usePageTitle('Set new password')
  const { user } = useAuth()

  // Extract and immediately erase the token from the URL fragment so it cannot be
  // sent in the Referer header or logged by the server. Lazy initializer runs once on mount.
  const [token] = useState<string | null>(() => {
    const hash = window.location.hash
    const match = hash.match(/[#&]token=([^&]+)/)
    history.replaceState(null, '', window.location.pathname)
    return match ? decodeURIComponent(match[1]) : null
  })

  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [touched, setTouched] = useState({ newPassword: false, confirmPassword: false })
  const [submitting, setSubmitting] = useState(false)
  const [status, setStatus] = useState<'idle' | 'success' | 'invalid' | 'error'>(() =>
    // If no token was present in the hash, start in invalid state.
    token === null ? 'invalid' : 'idle',
  )

  // Set no-referrer meta while on this page.
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'referrer'
    meta.content = 'no-referrer'
    document.head.appendChild(meta)
    return () => {
      document.head.removeChild(meta)
    }
  }, [])

  if (user) return <Navigate to={homePath(user.role)} replace />

  const passwordError = touched.newPassword ? validateNewPassword(newPassword) : null
  const confirmError =
    touched.confirmPassword && confirmPassword !== newPassword ? 'Passwords do not match.' : null
  const strength = passwordStrength(newPassword)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched({ newPassword: true, confirmPassword: true })
    if (validateNewPassword(newPassword) || newPassword !== confirmPassword) return
    if (!token) {
      setStatus('invalid')
      return
    }
    setSubmitting(true)
    try {
      await authService.resetPassword?.(token, newPassword)
      setStatus('success')
    } catch (err: unknown) {
      const detail =
        typeof (err as { body?: { detail?: string } })?.body?.detail === 'string'
          ? (err as { body: { detail: string } }).body.detail
          : ''
      if (detail.toLowerCase().includes('invalid') || detail.toLowerCase().includes('expired')) {
        setStatus('invalid')
      } else {
        setStatus('error')
      }
    } finally {
      setSubmitting(false)
    }
  }

  if (status === 'success') {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
        <h1 className="text-3xl font-semibold tracking-tight">Password changed</h1>
        <Alert tone="success" title="Password updated" role="alert" className="mt-6">
          Your password has been updated. Sign back in with your new password.
        </Alert>
        <p className="mt-6">
          <Link to="/login" className="font-medium underline underline-offset-4">
            Sign in
          </Link>
        </p>
      </div>
    )
  }

  if (status === 'invalid') {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
        <h1 className="text-3xl font-semibold tracking-tight">Link expired</h1>
        <Alert
          tone="error"
          title="This link is invalid or has expired"
          role="alert"
          className="mt-6"
        >
          Reset links expire after 30 minutes and can only be used once.
        </Alert>
        <p className="mt-6">
          <Link to="/forgot-password" className="font-medium underline underline-offset-4">
            Request a new reset link
          </Link>
        </p>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Set new password</h1>
      <p className="mt-2 text-ink-soft">Choose a new password for your account.</p>

      {status === 'error' && (
        <Alert tone="error" title="Something went wrong" role="alert" className="mt-6">
          We couldn't update your password right now. Please try again.
        </Alert>
      )}

      <form noValidate onSubmit={handleSubmit} className="mt-6">
        <fieldset disabled={submitting} className="space-y-4">
          <legend className="sr-only">Set new password</legend>

          <div className="space-y-1">
            <SecretField
              id="new-password"
              label="New password"
              autoComplete="new-password"
              value={newPassword}
              error={passwordError}
              onChange={(value) => setNewPassword(value)}
              onBlur={() => setTouched((prev) => ({ ...prev, newPassword: true }))}
            />
            {newPassword && (
              <p
                className={`text-sm ${
                  strength === 'strong'
                    ? 'text-green-600'
                    : strength === 'fair'
                      ? 'text-amber-600'
                      : 'text-red-600'
                }`}
              >
                Strength:{' '}
                {strength === 'strong' ? 'Strong' : strength === 'fair' ? 'Fair' : 'Weak'}
              </p>
            )}
          </div>

          <SecretField
            id="confirm-password"
            label="Confirm password"
            autoComplete="new-password"
            value={confirmPassword}
            error={confirmError}
            onChange={(value) => setConfirmPassword(value)}
            onBlur={() => setTouched((prev) => ({ ...prev, confirmPassword: true }))}
          />

          <Button
            type="submit"
            className="w-full"
            loading={submitting}
            icon={<KeyRound aria-hidden="true" className="size-5" />}
          >
            {submitting ? 'Saving…' : 'Set new password'}
          </Button>
        </fieldset>
      </form>
    </div>
  )
}
