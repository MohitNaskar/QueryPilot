import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { TextField } from './TextField'

interface SecretFieldProps {
  id: string
  label: string
  value: string
  error: string | null
  autoComplete: 'current-password' | 'new-password'
  hint?: string
  onChange: (value: string) => void
  onBlur: () => void
}

/** A secret input with its own show/hide control. Values stay in the parent's state. */
export function SecretField({
  id,
  label,
  value,
  error,
  autoComplete,
  hint,
  onChange,
  onBlur,
}: SecretFieldProps) {
  const [visible, setVisible] = useState(false)
  return (
    <TextField
      id={id}
      label={label}
      type={visible ? 'text' : 'password'}
      autoComplete={autoComplete}
      value={value}
      error={error}
      hint={hint}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
      trailing={
        <button
          type="button"
          aria-label={`Show ${label.toLowerCase()}`}
          aria-pressed={visible}
          onClick={() => setVisible((current) => !current)}
          className="inline-flex size-11 items-center justify-center rounded-md hover:bg-sage-tint"
        >
          {visible ? (
            <EyeOff aria-hidden="true" className="size-5" />
          ) : (
            <Eye aria-hidden="true" className="size-5" />
          )}
        </button>
      }
    />
  )
}
