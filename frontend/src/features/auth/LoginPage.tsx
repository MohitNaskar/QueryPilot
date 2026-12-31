import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Eye, EyeOff, LogIn } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { TextField } from '../../components/ui/TextField'
import { usePageTitle } from '../../hooks/usePageTitle'
import { canAccess, homePath } from '../../lib/access'
import { validateEmail, validatePassword } from '../../lib/validation'
import { AuthError, type AuthErrorCode } from '../../services/authService'
import type { DemoAccount, Role } from '../../services/types'

/** Only same-app paths this role may open are accepted as a return target. */
function returnPath(state: unknown, role: Role): string {
  const from = (state as { from?: unknown } | null)?.from
  if (typeof from === 'string' && from.startsWith('/') && !from.startsWith('//')) {
    if (!from.startsWith('/login') && !from.startsWith('/signup') && canAccess(role, from)) {
      return from
    }
  }
  return homePath(role)
}

export function LoginPage() {
  usePageTitle('Sign in')
  const { user, signIn, endedReason, demoAccounts } = useAuth()
  const location = useLocation()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [touched, setTouched] = useState({ email: false, password: false })
  const [submitting, setSubmitting] = useState(false)
  const [failure, setFailure] = useState<AuthErrorCode | null>(null)
  const [failureDetail, setFailureDetail] = useState<string | undefined>()
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  // After a failed attempt, return focus to the password field once the fieldset is enabled.
  // Account-state messages (pending, rejected, deactivated) are announced as alerts instead.
  useEffect(() => {
    if ((failure === 'invalid_credentials' || failure === 'unavailable') && !submitting) {
      passwordRef.current?.focus()
    }
  }, [failure, submitting])

  if (user) return <Navigate to={returnPath(location.state, user.role)} replace />

  const emailError = touched.email ? validateEmail(email) : null
  const passwordError = touched.password ? validatePassword(password) : null
  const returning = typeof (location.state as { from?: unknown } | null)?.from === 'string'

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched({ email: true, password: true })
    setFailure(null)
    setFailureDetail(undefined)

    if (validateEmail(email)) return emailRef.current?.focus()
    if (validatePassword(password)) return passwordRef.current?.focus()

    setSubmitting(true)
    try {
      await signIn({ email, password })
    } catch (error) {
      setFailure(error instanceof AuthError ? error.code : 'unavailable')
      setFailureDetail(error instanceof AuthError ? error.detail : undefined)
      setPassword('')
      setTouched((value) => ({ ...value, password: false }))
      setSubmitting(false)
    }
  }

  function fillDemo(demoEmail: string, demoPassword: string) {
    setEmail(demoEmail)
    setPassword(demoPassword)
    setTouched({ email: false, password: false })
    setFailure(null)
    setFailureDetail(undefined)
  }

  const roleAccounts = demoAccounts.filter((account) => account.group === 'roles')
  const stateAccounts = demoAccounts.filter((account) => account.group === 'states')

  return (
    <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Sign in</h1>
      <p className="mt-2 text-ink-soft">Sign in to ask questions about your data.</p>

      <div className="mt-6 space-y-3">
        {endedReason === 'expired' && !failure && (
          <Alert tone="warning" title="Your session expired" role="alert">
            For your security you were signed out.
            {returning ? ' Sign in again to return to your page.' : ' Sign in again to continue.'}
          </Alert>
        )}
        {endedReason === 'signed-out' && !failure && (
          <Alert tone="success" title="You have been signed out" />
        )}
        {failure === 'invalid_credentials' && (
          <Alert tone="error" title="Sign-in failed" role="alert">
            Email or password is incorrect. Check them and try again.
          </Alert>
        )}
        {failure === 'account_pending' && (
          <Alert tone="warning" title="Your account is waiting for admin approval" role="alert">
            Your password is correct, but an administrator has not approved your access request yet.
            You cannot use QueryPilot until they do.
          </Alert>
        )}
        {failure === 'account_rejected' && (
          <Alert tone="error" title="Your access request was rejected" role="alert">
            An administrator rejected your request, so you cannot sign in.
            {failureDetail && <span className="mt-1 block">Reason given: {failureDetail}</span>}
            <Link to="/contact" className="mt-1 inline-block underline underline-offset-4">
              Contact an administrator
            </Link>
          </Alert>
        )}
        {failure === 'account_deactivated' && (
          <Alert tone="error" title="Your account has been deactivated" role="alert">
            An administrator turned off this account, so you cannot sign in. Contact an
            administrator if you think this is a mistake.
            <Link to="/contact" className="mt-1 block underline underline-offset-4">
              Contact an administrator
            </Link>
          </Alert>
        )}
        {failure === 'unavailable' && (
          <Alert tone="error" title="Sign-in is unavailable" role="alert">
            Something went wrong. Try again in a moment.
          </Alert>
        )}
      </div>

      <form noValidate onSubmit={handleSubmit} className="mt-6">
        <fieldset disabled={submitting} className="space-y-4">
          <legend className="sr-only">Sign in</legend>
          <TextField
            id="email"
            ref={emailRef}
            label="Email"
            type="email"
            autoComplete="username"
            value={email}
            error={emailError}
            onChange={(event) => setEmail(event.target.value)}
            onBlur={() => setTouched((value) => ({ ...value, email: true }))}
          />
          <TextField
            id="password"
            ref={passwordRef}
            label="Password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            value={password}
            error={passwordError}
            onChange={(event) => setPassword(event.target.value)}
            onBlur={() => setTouched((value) => ({ ...value, password: true }))}
            trailing={
              <button
                type="button"
                aria-label="Show password"
                aria-pressed={showPassword}
                onClick={() => setShowPassword((value) => !value)}
                className="inline-flex size-11 items-center justify-center rounded-md hover:bg-sage-tint"
              >
                {showPassword ? (
                  <EyeOff aria-hidden="true" className="size-5" />
                ) : (
                  <Eye aria-hidden="true" className="size-5" />
                )}
              </button>
            }
          />
          <p className="text-right text-sm">
            <Link to="/forgot-password" className="underline underline-offset-4">
              Forgot password?
            </Link>
          </p>
          <Button
            type="submit"
            className="w-full"
            loading={submitting}
            icon={<LogIn aria-hidden="true" className="size-5" />}
          >
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </fieldset>
      </form>

      <p className="mt-6">
        Need an account?{' '}
        <Link to="/signup" className="font-medium underline underline-offset-4">
          Request access
        </Link>
      </p>

      {demoAccounts.length > 0 && (
      <section aria-labelledby="demo-accounts" className="mt-10 border-t border-sage pt-6">
        <h2 id="demo-accounts" className="flex items-center gap-2 font-semibold">
          <span className="rounded border border-ink px-1.5 text-xs font-semibold tracking-wide">
            DEMO
          </span>
          Demo accounts
        </h2>
        <p className="mt-2 text-sm text-ink-soft">
          Use a demo account to explore the app without signing up. Every demo account uses the
          password <code>{demoAccounts[0]?.password}</code>.
        </p>

        <h3 className="mt-4 text-sm font-semibold">Sign in as</h3>
        <ul className="divide-y divide-sage">
          {roleAccounts.map((account) => (
            <DemoAccountRow key={account.email} account={account} onFill={fillDemo} />
          ))}
        </ul>

        <h3 className="mt-4 text-sm font-semibold">Accounts that cannot sign in</h3>
        <p className="text-sm text-ink-soft">
          Try these to see what a person sees when their account is not active.
        </p>
        <ul className="divide-y divide-sage">
          {stateAccounts.map((account) => (
            <DemoAccountRow key={account.email} account={account} onFill={fillDemo} />
          ))}
        </ul>
      </section>
      )}
    </div>
  )
}

function DemoAccountRow({
  account,
  onFill,
}: {
  account: DemoAccount
  onFill: (email: string, password: string) => void
}) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="font-medium">{account.label}</p>
        <p className="break-all text-sm text-ink-soft">{account.email}</p>
        <p className="text-sm text-ink-soft">{account.description}</p>
      </div>
      <Button variant="secondary" onClick={() => onFill(account.email, account.password)}>
        Fill form
        <span className="sr-only"> with {account.label}</span>
      </Button>
    </li>
  )
}
