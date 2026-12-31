import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { Mail } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { TextField } from '../../components/ui/TextField'
import { usePageTitle } from '../../hooks/usePageTitle'
import { homePath } from '../../lib/access'
import { validateEmail } from '../../lib/validation'
import { authService } from '../../services'

export function ForgotPasswordPage() {
  usePageTitle('Reset password')
  const { user } = useAuth()
  const emailRef = useRef<HTMLInputElement>(null)

  const [email, setEmail] = useState('')
  const [touched, setTouched] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [status, setStatus] = useState<'idle' | 'sent' | 'rate_limited' | 'error'>('idle')

  // Set no-referrer so the reset link in the email body cannot leak via the Referer header
  // if a mail client happens to pre-fetch the link URL.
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

  const emailError = touched ? validateEmail(email) : null

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched(true)
    if (validateEmail(email)) {
      emailRef.current?.focus()
      return
    }
    setSubmitting(true)
    try {
      await authService.requestPasswordReset?.(email)
      setStatus('sent')
    } catch (err: unknown) {
      const status = (err as { status?: number })?.status
      if (status === 429) {
        setStatus('rate_limited')
      } else {
        setStatus('error')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Reset password</h1>
      <p className="mt-2 text-ink-soft">Enter your email and we'll send you a reset link.</p>

      {status === 'sent' && (
        <Alert tone="success" title="Check your inbox" role="alert" className="mt-6">
          If that email has an account, we've sent a reset link. Check your inbox (and spam folder).
          The link is valid for 30 minutes.
        </Alert>
      )}

      {status === 'rate_limited' && (
        <Alert tone="error" title="Too many attempts" role="alert" className="mt-6">
          Too many attempts — please try again in a minute.
        </Alert>
      )}

      {status === 'error' && (
        <Alert tone="error" title="Something went wrong" role="alert" className="mt-6">
          We couldn't send the link right now. Please try again in a moment.
        </Alert>
      )}

      {status === 'idle' && (
        <form noValidate onSubmit={handleSubmit} className="mt-6">
          <fieldset disabled={submitting} className="space-y-4">
            <legend className="sr-only">Reset password</legend>
            <TextField
              id="email"
              ref={emailRef}
              label="Email"
              type="email"
              autoComplete="username"
              value={email}
              error={emailError}
              onChange={(event) => setEmail(event.target.value)}
              onBlur={() => setTouched(true)}
            />
            <Button
              type="submit"
              className="w-full"
              loading={submitting}
              icon={<Mail aria-hidden="true" className="size-5" />}
            >
              {submitting ? 'Sending…' : 'Send reset link'}
            </Button>
          </fieldset>
        </form>
      )}

      <p className="mt-6">
        <Link to="/login" className="font-medium underline underline-offset-4">
          Back to sign in
        </Link>
      </p>
    </div>
  )
}
