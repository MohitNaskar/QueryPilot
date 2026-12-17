import { cn } from '../../lib/cn'
import { formatCell } from '../../lib/format'
import type { ResultColumn, ResultRow } from '../../services/types'

interface ResultsTableProps {
  columns: ResultColumn[]
  rows: ResultRow[]
  caption: string
}

/** Values are rendered as text. The wrapper scrolls on its own and is keyboard focusable. */
export function ResultsTable({ columns, rows, caption }: ResultsTableProps) {
  const numeric = (column: ResultColumn) => column.kind !== 'text'

  return (
    <div
      role="region"
      aria-label={`${caption}, scrollable`}
      tabIndex={0}
      className="relative overflow-x-auto rounded-md border border-ink-soft bg-raised"
    >
      <table className="w-full min-w-max border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-sage-tint">
          <tr className="border-b-2 border-ink-soft">
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={cn('px-3 py-2 font-semibold', numeric(column) && 'text-right')}
              >
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-sage">
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="px-3 py-3 text-ink-soft">
                0 rows
              </td>
            </tr>
          ) : (
            rows.map((row, index) => (
              <tr key={index}>
                {columns.map((column, columnIndex) => {
                  const text = formatCell(row[column.key] ?? null, column.kind)
                  return columnIndex === 0 ? (
                    <th key={column.key} scope="row" className="px-3 py-2 font-medium">
                      {text}
                    </th>
                  ) : (
                    <td
                      key={column.key}
                      className={cn('px-3 py-2', numeric(column) && 'text-right')}
                    >
                      {text}
                    </td>
                  )
                })}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  )
}
