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
  /**
   * Mutual-exclusion mode. When both are provided the field is visible only when
   * visibleField === id. The eye button calls onToggle(id); the parent toggles the state.
   * When absent the field manages its own visibility internally.
   */
  visibleField?: string | null
  onToggle?: (id: string) => void
}

/** A password input with a show/hide eye button. */
export function SecretField({
  id,
  label,
  value,
  error,
  autoComplete,
  hint,
  onChange,
  onBlur,
  visibleField,
  onToggle,
}: SecretFieldProps) {
  const [internalVisible, setInternalVisible] = useState(false)
  const controlled = visibleField !== undefined && onToggle !== undefined
  const visible = controlled ? visibleField === id : internalVisible
  const handleToggle = controlled
    ? () => onToggle(id)
    : () => setInternalVisible((v) => !v)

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
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          aria-pressed={visible}
          onClick={handleToggle}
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
