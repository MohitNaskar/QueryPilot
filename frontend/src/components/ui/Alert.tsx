import type { ReactNode } from 'react'
import { CircleAlert, Clock, Info, CircleCheck } from 'lucide-react'
import { cn } from '../../lib/cn'

type Tone = 'info' | 'error' | 'warning' | 'success'

const TONES: Record<Tone, { icon: typeof Info; border: string; title: string }> = {
  info: { icon: Info, border: 'border-ink-soft', title: 'text-ink' },
  error: { icon: CircleAlert, border: 'border-danger', title: 'text-danger' },
  warning: { icon: Clock, border: 'border-warning', title: 'text-warning' },
  success: { icon: CircleCheck, border: 'border-ink', title: 'text-ink' },
}

interface AlertProps {
  tone: Tone
  title: string
  children?: ReactNode
  /** "alert" interrupts screen readers; use "status" for polite announcements. */
  role?: 'alert' | 'status'
  className?: string
}

export function Alert({ tone, title, children, role = 'status', className }: AlertProps) {
  const { icon: Icon, border, title: titleColor } = TONES[tone]
  return (
    <div
      role={role}
      className={cn('flex gap-3 rounded-md border-2 bg-raised p-3', border, className)}
    >
      <Icon aria-hidden="true" className={cn('mt-0.5 size-5 shrink-0', titleColor)} />
      <div className="min-w-0">
        <p className={cn('font-semibold', titleColor)}>{title}</p>
        {children && <div className="mt-0.5 text-ink-soft">{children}</div>}
      </div>
    </div>
  )
}
