import { useCallback, useState } from 'react'
import { Search } from 'lucide-react'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { TextField } from '../../components/ui/TextField'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { formatInteger } from '../../lib/format'
import { queryService } from '../../services'
import type { SchemaMetadata, SchemaTable } from '../../services/types'
import { ColumnBadges } from './ColumnBadges'

function filterTables(schema: SchemaMetadata, search: string): SchemaTable[] {
  const q = search.trim().toLowerCase()
  if (!q) return schema.tables
  return schema.tables
    .map((table) =>
      table.name.toLowerCase().includes(q)
        ? table
        : { ...table, columns: table.columns.filter((c) => c.name.toLowerCase().includes(q)) },
    )
    .filter((table) => table.columns.length > 0)
}

export function SchemaPage() {
  usePageTitle('Schema')
  const [search, setSearch] = useState('')
  const load = useCallback(() => queryService.getSchema(), [])
  const { state, reload } = useAsyncData(load)

  return (
    <Page>
      <PageHeader
        title="Schema explorer"
        description="The tables and columns that questions can use, how they relate, and which columns hold sensitive data."
      />

      {state.status === 'loading' && (
        <p role="status" className="text-ink-soft">
          Loading schema…
        </p>
      )}
      {state.status === 'error' && (
        <Alert tone="error" title="The schema could not be loaded" role="alert">
          <Button variant="secondary" className="mt-2" onClick={reload}>
            Try again
          </Button>
        </Alert>
      )}

      {state.status === 'ready' && (
        <SchemaContent schema={state.data} search={search} onSearch={setSearch} />
      )}
    </Page>
  )
}

function SchemaContent({
  schema,
  search,
  onSearch,
}: {
  schema: SchemaMetadata
  search: string
  onSearch: (value: string) => void
}) {
  const tables = filterTables(schema, search)

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="relative w-full max-w-sm">
          <TextField
            id="schema-search"
            label="Find a table or column"
            type="search"
            value={search}
            onChange={(event) => onSearch(event.target.value)}
            trailing={<Search aria-hidden="true" className="mr-3 size-5" />}
          />
        </div>
        <p className="text-sm text-ink-soft">
          Database: {schema.database}. <span className="font-medium text-ink">PK</span> primary key,{' '}
          <span className="font-medium text-ink">FK</span> foreign key,{' '}
          <span className="font-medium text-warning">Sensitive</span> personal data.
        </p>
      </div>

      <p role="status" className="sr-only">
        {tables.length} {tables.length === 1 ? 'table' : 'tables'} shown
      </p>

      {tables.length === 0 && (
        <p className="text-ink-soft">Nothing matches “{search}”. Try a shorter name.</p>
      )}

      {tables.map((table) => (
        <section key={table.name} aria-labelledby={`t-${table.name}`}>
          <h2 id={`t-${table.name}`} className="font-mono text-xl font-semibold">
            {table.name}
          </h2>
          <p className="mt-1 text-ink-soft">
            {table.description} About {formatInteger(table.rowEstimate)} rows.
          </p>
          <div
            role="region"
            aria-label={`Columns of ${table.name}, scrollable`}
            tabIndex={0}
            className="relative mt-3 overflow-x-auto rounded-md border border-ink-soft bg-raised"
          >
            <table className="w-full min-w-max border-collapse text-left">
              <caption className="sr-only">Columns of {table.name}</caption>
              <thead className="bg-sage-tint">
                <tr className="border-b-2 border-ink-soft">
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Column
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Type
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Nullable
                  </th>
                  <th scope="col" className="px-3 py-2 font-semibold">
                    Keys and flags
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-sage">
                {table.columns.map((column) => (
                  <tr key={column.name}>
                    <th scope="row" className="px-3 py-2 font-mono text-sm font-medium">
                      {column.name}
                    </th>
                    <td className="px-3 py-2 font-mono text-sm">{column.type}</td>
                    <td className="px-3 py-2">{column.nullable ? 'Yes' : 'No'}</td>
                    <td className="px-3 py-2">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <ColumnBadges column={column} />
                        {column.sensitive && (
                          <span className="text-sm text-ink-soft">{column.sensitive}</span>
                        )}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}

      <section aria-labelledby="relationships">
        <h2 id="relationships" className="text-xl font-semibold">
          Relationships
        </h2>
        <ul className="mt-3 divide-y divide-sage border-y border-sage">
          {schema.relationships.map((rel) => (
            <li
              key={`${rel.from.table}.${rel.from.column}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5"
            >
              <span className="font-mono text-sm">
                {rel.from.table}.{rel.from.column}
              </span>
              <span aria-hidden="true">→</span>
              <span className="sr-only">references</span>
              <span className="font-mono text-sm">
                {rel.to.table}.{rel.to.column}
              </span>
              <span className="text-sm text-ink-soft">
                many {rel.from.table} to one {rel.to.table}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
