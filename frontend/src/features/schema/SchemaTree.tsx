import { useCallback } from 'react'
import { ChevronRight } from 'lucide-react'
import { useAsyncData } from '../../hooks/useAsyncData'
import { formatInteger } from '../../lib/format'
import { queryService } from '../../services'
import { ColumnBadges } from './ColumnBadges'

/**
 * Schema outline for the Ask side panel. Each table is a native disclosure (details/summary),
 * so it works with Enter and Space and is announced as expandable. Opening one lists every
 * column with its type, key markers and sensitive flag.
 */
export function SchemaTree() {
  const load = useCallback(() => queryService.getSchema(), [])
  const { state, reload } = useAsyncData(load)

  if (state.status === 'loading') {
    return (
      <p role="status" className="p-4 text-ink-soft">
        Loading schema…
      </p>
    )
  }
  if (state.status === 'error') {
    return (
      <div className="p-4">
        <p role="alert" className="text-danger">
          The schema could not be loaded.
        </p>
        <button
          type="button"
          onClick={reload}
          className="mt-2 min-h-11 underline underline-offset-4"
        >
          Try again
        </button>
      </div>
    )
  }

  return (
    <div className="p-2">
      <p className="px-2 pb-1 text-sm text-ink-soft">{state.data.database}</p>
      <p className="px-2 pb-2 text-sm text-ink-soft">Select a table to see its columns.</p>
      <ul className="space-y-1">
        {state.data.tables.map((table) => (
          <li key={table.name}>
            <details className="group">
              <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-md px-2 hover:bg-raised [&::-webkit-details-marker]:hidden">
                <ChevronRight
                  aria-hidden="true"
                  className="size-4 shrink-0 transition-transform group-open:rotate-90"
                />
                <span className="font-mono text-sm font-medium">{table.name}</span>
                <span className="ml-auto text-xs text-ink-soft">
                  {table.columns.length} columns · {formatInteger(table.rowEstimate)} rows
                </span>
              </summary>
              <div className="mb-2 ml-4 border-l-2 border-sage pl-3">
                <p className="py-1 text-sm text-ink-soft">{table.description}</p>
                <ul>
                  {table.columns.map((column) => (
                    <li key={column.name} className="py-1.5">
                      <p className="flex flex-wrap items-baseline gap-x-2">
                        <span className="font-mono text-sm font-medium">{column.name}</span>
                        <span className="font-mono text-xs text-ink-soft">{column.type}</span>
                      </p>
                      <p className="mt-0.5 flex flex-wrap gap-1">
                        <ColumnBadges column={column} />
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          </li>
        ))}
      </ul>
    </div>
  )
}
