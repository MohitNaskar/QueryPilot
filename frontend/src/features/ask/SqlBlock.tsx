import { useId, useState } from 'react'
import { ChevronRight, CircleX } from 'lucide-react'
import { CopyButton } from '../../components/ui/CopyButton'
import { cn } from '../../lib/cn'
import type { SqlAttempt } from '../../services/types'

interface SqlBlockProps {
  attempts: SqlAttempt[]
  defaultOpen?: boolean
}

/** SQL is rendered as text only, never as HTML. */
export function SqlBlock({ attempts, defaultOpen = false }: SqlBlockProps) {
  const [open, setOpen] = useState(defaultOpen)
  const panelId = useId()
  const final = attempts.at(-1)
  if (!final) return null

  const versions = attempts.length > 1 ? ` (${attempts.length} versions)` : ''

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((value) => !value)}
          className="inline-flex min-h-11 items-center gap-1.5 rounded-md pr-3 font-semibold hover:bg-sage-tint"
        >
          <ChevronRight
            aria-hidden="true"
            className={cn('size-5 transition-transform', open && 'rotate-90')}
          />
          SQL{versions}
        </button>
        <CopyButton text={final.sql} label={attempts.length > 1 ? 'Copy final SQL' : 'Copy SQL'} />
      </div>

      {open && (
        <div id={panelId} className="mt-2 space-y-4">
          {attempts.map((attempt, index) => (
            <div key={index}>
              {attempts.length > 1 && (
                <p className="mb-1 text-sm font-medium">
                  Attempt {index + 1} of {attempts.length}
                  {attempt.error ? ' · failed' : ' · final'}
                </p>
              )}
              <pre
                tabIndex={0}
                aria-label={`SQL attempt ${index + 1}`}
                className="overflow-x-auto rounded-md border border-ink-soft bg-raised p-3 font-mono text-sm leading-relaxed"
              >
                <code>{attempt.sql}</code>
              </pre>
              {attempt.error && (
                <p className="mt-1 flex items-start gap-1.5 text-sm font-medium text-danger">
                  <CircleX aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                  <span className="min-w-0 break-words">Database error: {attempt.error}</span>
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
