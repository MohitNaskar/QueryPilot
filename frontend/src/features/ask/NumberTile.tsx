import { formatExact } from '../../lib/chartFormat'
import type { ChartSpec, ResultRow } from '../../services/types'

/** A single value is shown large, with its label and a plain-text comparison. */
export function NumberTile({
  spec,
  rows,
}: {
  spec: Extract<ChartSpec, { kind: 'number' }>
  rows: ResultRow[]
}) {
  const value = Number(rows[0]?.[spec.valueKey])
  const text = Number.isFinite(value) ? formatExact(spec.unit, value) : '—'

  return (
    <figure>
      <figcaption className="mb-2 font-medium">{spec.title}</figcaption>
      <div
        role="group"
        aria-label={`${spec.valueLabel}: ${text}`}
        className="rounded-md border border-ink-soft bg-raised p-5"
      >
        <p className="text-sm font-semibold uppercase tracking-wide text-ink-soft">
          {spec.valueLabel}
        </p>
        <p className="mt-1 text-4xl font-semibold tabular-nums tracking-tight sm:text-6xl">
          {text}
        </p>
        {spec.caption && <p className="mt-2 text-ink-soft">{spec.caption}</p>}
      </div>
      <p className="mt-1 text-sm text-ink-soft">The same value is in the results table below.</p>
    </figure>
  )
}
