import type { ComponentProps } from 'react'
import { CircleAlert } from 'lucide-react'
import { cn } from '../../lib/cn'

interface TextAreaFieldProps extends ComponentProps<'textarea'> {
  id: string
  label: string
  error?: string | null
  hint?: string
}

export function TextAreaField({ id, label, error, hint, className, ...rest }: TextAreaFieldProps) {
  const errorId = `${id}-error`
  const hintId = `${id}-hint`
  const describedBy = [error ? errorId : null, hint ? hintId : null].filter(Boolean).join(' ')

  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      <textarea
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        className={cn(
          'block min-h-32 w-full rounded-md bg-raised px-3 py-2 text-base',
          error ? 'border-2 border-danger' : 'border-2 border-ink-soft',
        )}
        {...rest}
      />
      {hint && (
        <p id={hintId} className="mt-1 text-sm text-ink-soft">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="mt-1 flex items-start gap-1.5 text-sm font-medium text-danger">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {error}
        </p>
      )}
    </div>
  )
}
