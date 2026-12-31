import emailjs from '@emailjs/browser'
import { useState } from 'react'
import { Send } from 'lucide-react'
import { Page, PageHeader } from '../components/layout/Page'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { TextAreaField } from '../components/ui/TextAreaField'
import { TextField } from '../components/ui/TextField'
import { usePageTitle } from '../hooks/usePageTitle'
import { validateEmail } from '../lib/validation'

const SERVICE_ID = 'service_tdvczdr'
const TEMPLATE_ID = 'template_vikrvlf'
const PUBLIC_KEY = 'FgwTZwlJTPiPyGYGs'

interface ContactMessage {
  name: string
  email: string
  subject: string
  message: string
}

type Field = keyof ContactMessage

const EMPTY: ContactMessage = { name: '', email: '', subject: '', message: '' }

function validate(values: ContactMessage): Partial<Record<Field, string>> {
  const errors: Partial<Record<Field, string>> = {}
  if (!values.name.trim()) errors.name = 'Enter your name.'
  const emailError = validateEmail(values.email)
  if (emailError) errors.email = emailError
  if (!values.subject.trim()) errors.subject = 'Enter a subject.'
  if (values.message.trim().length < 10) errors.message = 'Write at least 10 characters.'
  return errors
}

export function ContactPage() {
  usePageTitle('Contact')
  const [values, setValues] = useState<ContactMessage>(EMPTY)
  const [touched, setTouched] = useState<Partial<Record<Field, boolean>>>({})
  const [status, setStatus] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle')

  const errors = validate(values)
  const shown = (field: Field) => (touched[field] ? (errors[field] ?? null) : null)
  const bind = (field: Field) => ({
    value: values[field],
    onChange: (event: { target: { value: string } }) =>
      setValues((current) => ({ ...current, [field]: event.target.value })),
    onBlur: () => setTouched((current) => ({ ...current, [field]: true })),
    error: shown(field),
  })

  async function handleSubmit(event: { preventDefault(): void }) {
    event.preventDefault()
    setTouched({ name: true, email: true, subject: true, message: true })
    const firstInvalid = (['name', 'email', 'subject', 'message'] as Field[]).find((f) => errors[f])
    if (firstInvalid) return document.getElementById(`contact-${firstInvalid}`)?.focus()

    setStatus('sending')
    try {
      await emailjs.send(
        SERVICE_ID,
        TEMPLATE_ID,
        {
          from_name: values.name,
          from_email: values.email,
          subject: values.subject,
          message: values.message,
          reply_to: values.email,
        },
        PUBLIC_KEY,
      )
      setStatus('sent')
    } catch {
      setStatus('error')
    }
  }

  if (status === 'sent') {
    return (
      <Page narrow>
        <PageHeader title="Contact" />
        <Alert tone="success" title="Message sent">
          Thanks for reaching out. We'll get back to you as soon as possible.
        </Alert>
        <Button
          variant="secondary"
          className="mt-4"
          onClick={() => {
            setValues(EMPTY)
            setTouched({})
            setStatus('idle')
          }}
        >
          Write another message
        </Button>
      </Page>
    )
  }

  return (
    <Page narrow>
      <PageHeader title="Contact" description="Questions about QueryPilot, the terms or privacy." />

      {status === 'error' && (
        <Alert tone="error" title="Your message could not be sent" role="alert" className="mb-6">
          Something went wrong. Your text is still here, so you can try again.
        </Alert>
      )}

      <form noValidate onSubmit={handleSubmit}>
        <fieldset disabled={status === 'sending'} className="space-y-4">
          <legend className="sr-only">Contact form</legend>
          <TextField id="contact-name" label="Name" autoComplete="name" {...bind('name')} />
          <TextField
            id="contact-email"
            label="Email"
            type="email"
            autoComplete="email"
            {...bind('email')}
          />
          <TextField id="contact-subject" label="Subject" {...bind('subject')} />
          <TextAreaField id="contact-message" label="Message" {...bind('message')} />
          <Button
            type="submit"
            loading={status === 'sending'}
            icon={<Send aria-hidden="true" className="size-5" />}
          >
            {status === 'sending' ? 'Sending…' : status === 'error' ? 'Try again' : 'Send message'}
          </Button>
        </fieldset>
      </form>
    </Page>
  )
}
