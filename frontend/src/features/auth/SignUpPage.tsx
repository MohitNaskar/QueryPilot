import { useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { Send } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { SecretField } from '../../components/ui/SecretField'
import { TextAreaField } from '../../components/ui/TextAreaField'
import { TextField } from '../../components/ui/TextField'
import { usePageTitle } from '../../hooks/usePageTitle'
import { homePath } from '../../lib/access'
import { validateEmail } from '../../lib/validation'
import { authService } from '../../services'

const MIN_PASSWORD_LENGTH = 12
const MAX_REASON_LENGTH = 500

type Field = 'name' | 'email' | 'password' | 'confirm' | 'reason'
type Values = Record<Field, string>

const EMPTY: Values = { name: '', email: '', password: '', confirm: '', reason: '' }
const ORDER: Field[] = ['name', 'email', 'password', 'confirm', 'reason']

function validate(values: Values): Partial<Record<Field, string>> {
  const errors: Partial<Record<Field, string>> = {}
  const name = values.name.trim().length
  if (name < 2) errors.name = 'Enter your full name.'
  else if (name > 60) errors.name = 'Use 60 characters or fewer.'

  const emailError = validateEmail(values.email)
  if (emailError) errors.email = emailError

  if (values.password.length < MIN_PASSWORD_LENGTH) {
    errors.password = `Use at least ${MIN_PASSWORD_LENGTH} characters.`
  } else if (!/[a-zA-Z]/.test(values.password) || !/[0-9]/.test(values.password)) {
    errors.password = 'Must contain at least one letter and one digit.'
  }
  if (values.confirm !== values.password) errors.confirm = 'The two passwords do not match.'

  const reason = values.reason.trim().length
  if (reason < 10) errors.reason = 'Tell the administrator why you need access (10+ characters).'
  else if (reason > MAX_REASON_LENGTH)
    errors.reason = `Use ${MAX_REASON_LENGTH} characters or fewer.`
  return errors
}

/**
 * Access request. There is deliberately no role field: an administrator chooses the role when
 * they approve. The new account cannot sign in until then.
 */
export function SignUpPage() {
  usePageTitle('Request access')
  const { user } = useAuth()
  const [values, setValues] = useState<Values>(EMPTY)
  const [touched, setTouched] = useState<Partial<Record<Field, boolean>>>({})
  const [status, setStatus] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')
  const [visibleField, setVisibleField] = useState<string | null>(null)
  const toggleField = (id: string) => setVisibleField((prev) => (prev === id ? null : id))

  if (user) return <Navigate to={homePath(user.role)} replace />

  const errors = validate(values)
  const shown = (field: Field) => (touched[field] ? (errors[field] ?? null) : null)
  const set = (field: Field) => (value: string) => {
    setValues((current) => ({ ...current, [field]: value }))
    if (status === 'error') setStatus('idle')
  }
  const blur = (field: Field) => () => setTouched((current) => ({ ...current, [field]: true }))

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setTouched({ name: true, email: true, password: true, confirm: true, reason: true })
    const firstInvalid = ORDER.find((field) => errors[field])
    if (firstInvalid) return document.getElementById(`signup-${firstInvalid}`)?.focus()

    setStatus('sending')
    try {
      await authService.signUp({
        name: values.name,
        email: values.email,
        password: values.password,
        reason: values.reason,
      })
      // Drop what was typed, including the password, as soon as the request is sent.
      setValues(EMPTY)
      setStatus('sent')
    } catch {
      setStatus('error')
    }
  }

  if (status === 'sent') {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
        <h1 className="text-3xl font-semibold tracking-tight">Waiting for admin approval</h1>
        <Alert tone="warning" title="Your access request was sent" className="mt-6">
          An administrator will review it. You cannot sign in until they approve it, and they will
          choose your role.
        </Alert>
        <ul className="mt-6 list-disc space-y-1 pl-6 text-ink-soft">
          <li>Signing in before then shows that your account is still pending.</li>
          <li>If the request is rejected, you will see the reason when you try to sign in.</li>
        </ul>
        <Link
          to="/login"
          className="mt-6 inline-flex min-h-11 items-center font-medium underline underline-offset-4"
        >
          Back to sign in
        </Link>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-md px-4 py-10 sm:py-16">
      <h1 className="text-3xl font-semibold tracking-tight">Request access</h1>
      <p className="mt-2 text-ink-soft">
        Ask an administrator for an account. You cannot sign in until they approve it, and they
        choose your role.
      </p>
      {status === 'error' && (
        <Alert tone="error" title="Your request could not be sent" role="alert" className="mt-4">
          Something went wrong. Your answers are still here, so you can try again.
        </Alert>
      )}

      <form noValidate onSubmit={handleSubmit} className="mt-6">
        <fieldset disabled={status === 'sending'} className="space-y-4">
          <legend className="sr-only">Request access</legend>
          <TextField
            id="signup-name"
            label="Full name"
            autoComplete="name"
            value={values.name}
            error={shown('name')}
            onChange={(event) => set('name')(event.target.value)}
            onBlur={blur('name')}
          />
          <TextField
            id="signup-email"
            label="Work email"
            type="email"
            autoComplete="email"
            value={values.email}
            error={shown('email')}
            hint="Use the email address you use at work."
            onChange={(event) => set('email')(event.target.value)}
            onBlur={blur('email')}
          />
          <SecretField
            id="signup-password"
            label="Password"
            autoComplete="new-password"
            value={values.password}
            error={shown('password')}
            hint={`At least ${MIN_PASSWORD_LENGTH} characters with a letter and a digit.`}
            onChange={set('password')}
            onBlur={blur('password')}
            visibleField={visibleField}
            onToggle={toggleField}
          />
          <SecretField
            id="signup-confirm"
            label="Confirm password"
            autoComplete="new-password"
            value={values.confirm}
            error={shown('confirm')}
            onChange={set('confirm')}
            onBlur={blur('confirm')}
            visibleField={visibleField}
            onToggle={toggleField}
          />
          <TextAreaField
            id="signup-reason"
            label="Why do you need access?"
            value={values.reason}
            error={shown('reason')}
            maxLength={MAX_REASON_LENGTH}
            hint="Your administrator reads this before deciding."
            onChange={(event) => set('reason')(event.target.value)}
            onBlur={blur('reason')}
          />
          <Button
            type="submit"
            className="w-full"
            loading={status === 'sending'}
            icon={<Send aria-hidden="true" className="size-5" />}
          >
            {status === 'sending' ? 'Sending…' : 'Request access'}
          </Button>
        </fieldset>
      </form>

      <p className="mt-6">
        Already approved?{' '}
        <Link to="/login" className="font-medium underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </div>
  )
}
