import type { ComponentProps, ReactNode } from 'react'
import { CircleAlert } from 'lucide-react'
import { cn } from '../../lib/cn'

interface TextFieldProps extends ComponentProps<'input'> {
  id: string
  label: string
  error?: string | null
  hint?: string
  /** Rendered inside the field on the right, e.g. a show/hide button. */
  trailing?: ReactNode
}

export function TextField({
  id,
  label,
  error,
  hint,
  trailing,
  className,
  ...rest
}: TextFieldProps) {
  const errorId = `${id}-error`
  const hintId = `${id}-hint`
  const describedBy = [error ? errorId : null, hint ? hintId : null].filter(Boolean).join(' ')

  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy || undefined}
          className={cn(
            'block min-h-11 w-full rounded-md bg-raised px-3 py-2 text-base text-ink',
            error ? 'border-2 border-danger' : 'border-2 border-ink-soft',
            !!trailing && 'pr-14',
          )}
          {...rest}
        />
        {trailing && <div className="absolute inset-y-0 right-0 flex items-center">{trailing}</div>}
      </div>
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
