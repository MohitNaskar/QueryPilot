import type { ComponentProps } from 'react'
import { ChevronDown } from 'lucide-react'
import { cn } from '../../lib/cn'

interface SelectFieldProps extends ComponentProps<'select'> {
  id: string
  label: string
}

export function SelectField({ id, label, className, children, ...rest }: SelectFieldProps) {
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      <div className="relative">
        <select
          id={id}
          className={cn(
            'block min-h-11 w-full appearance-none rounded-md border-2 border-ink-soft bg-raised py-2 pl-3 pr-10 text-base',
          )}
          {...rest}
        >
          {children}
        </select>
        <ChevronDown
          aria-hidden="true"
          className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2"
        />
      </div>
    </div>
  )
}
