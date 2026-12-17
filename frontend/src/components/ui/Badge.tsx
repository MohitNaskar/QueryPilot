import type { ComponentType } from 'react'
import { cn } from '../../lib/cn'
import type { Tone } from '../../lib/runStatus'

export type BadgeIcon = ComponentType<{ className?: string; 'aria-hidden'?: boolean | 'true' }>

const TONE_TEXT: Record<Tone, string> = {
  ok: 'text-ink',
  warning: 'text-warning',
  danger: 'text-danger',
  neutral: 'text-ink-soft',
}

const TONE_BORDER: Record<Tone, string> = {
  ok: 'border-ink',
  warning: 'border-warning',
  danger: 'border-danger',
  neutral: 'border-ink-soft',
}

/** Status as icon + words, with colour only as reinforcement. */
export function Badge({
  label,
  tone,
  icon: Icon,
  spin = false,
}: {
  label: string
  tone: Tone
  icon: BadgeIcon
  spin?: boolean
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border bg-raised px-2 py-0.5 text-sm font-medium',
        TONE_TEXT[tone],
        TONE_BORDER[tone],
      )}
    >
      <Icon aria-hidden="true" className={cn('size-4', spin && 'motion-safe:animate-spin')} />
      {label}
    </span>
  )
}
