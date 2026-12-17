import { KeyRound, Link2, Lock } from 'lucide-react'
import type { SchemaColumn } from '../../services/types'

/** Key and sensitivity markers: icon + short word, never colour alone. */
export function ColumnBadges({ column }: { column: SchemaColumn }) {
  // bg-raised keeps badge text at AA even when the badge sits on the sage tint.
  const badge =
    'inline-flex items-center gap-1 rounded border border-ink-soft bg-raised px-1.5 text-xs font-medium'
  return (
    <>
      {column.primaryKey && (
        <span className={badge}>
          <KeyRound aria-hidden="true" className="size-3" />
          PK<span className="sr-only"> primary key</span>
        </span>
      )}
      {column.references && (
        <span className={badge}>
          <Link2 aria-hidden="true" className="size-3" />
          FK<span className="sr-only"> foreign key</span>
          <span className="font-mono">
            {' '}
            → {column.references.table}.{column.references.column}
          </span>
        </span>
      )}
      {column.sensitive && (
        <span className={`${badge} border-warning text-warning`}>
          <Lock aria-hidden="true" className="size-3" />
          Sensitive
          <span className="sr-only">: {column.sensitive}</span>
        </span>
      )}
    </>
  )
}
