import { useEffect, useRef, useState } from 'react'
import { History, PanelRightClose, PanelRightOpen, Table2 } from 'lucide-react'
import { Modal } from '../../components/ui/Modal'
import { useMediaQuery } from '../../hooks/useMediaQuery'
import { usePageTitle } from '../../hooks/usePageTitle'
import { SchemaTree } from '../schema/SchemaTree'
import { AnswerCard } from './AnswerCard'
import { AskInput } from './AskInput'
import { EmptyThread } from './EmptyThread'
import { RecentPanel } from './RecentPanel'
import { useAsk } from './useAsk'

const DESKTOP = '(min-width: 1024px)'

export function AskPage() {
  usePageTitle('Ask')
  const { runs, submit, cancel, announcement } = useAsk()
  const isSubmitting = runs.some((r) => r.status === 'running')
  const desktop = useMediaQuery(DESKTOP)
  const [schemaCollapsed, setSchemaCollapsed] = useState(false)
  const [drawer, setDrawer] = useState<'recent' | 'schema' | null>(null)

  const recentButton = useRef<HTMLButtonElement>(null)
  const schemaButton = useRef<HTMLButtonElement>(null)
  const lastCard = useRef<HTMLLIElement>(null)
  const knownCount = useRef(runs.length)

  // Bring a newly asked question into view.
  useEffect(() => {
    if (runs.length > knownCount.current) lastCard.current?.scrollIntoView({ block: 'start' })
    knownCount.current = runs.length
  }, [runs.length])

  const refreshKey = runs.map((run) => `${run.id}:${run.status}`).join(',')
  const closeDrawer = () => setDrawer(null)

  const recent = <RecentPanel refreshKey={refreshKey} onNavigate={closeDrawer} />

  // Panels fill the viewport below the navbar and above the Demo dock (--dock-h, 0 when hidden).
  const panelHeight = 'h-[calc(100dvh-4rem-var(--dock-h,0px))]'

  return (
    <div className="mx-auto flex w-full max-w-[90rem]">
      {desktop && (
        <aside
          aria-label="Recent questions"
          className={`sticky top-16 ${panelHeight} w-72 shrink-0 self-start overflow-y-auto border-r border-sage bg-sage-tint`}
        >
          {recent}
        </aside>
      )}

      <div className="flex min-h-[calc(100dvh-4rem-var(--dock-h,0px))] min-w-0 flex-1 flex-col">
        {!desktop && (
          <div className="flex flex-wrap gap-2 border-b border-sage px-4 py-2">
            <button
              ref={recentButton}
              type="button"
              aria-haspopup="dialog"
              onClick={() => setDrawer('recent')}
              className="inline-flex min-h-11 items-center gap-2 rounded-md border-2 border-ink-soft bg-raised px-3 font-medium hover:bg-sage-tint"
            >
              <History aria-hidden="true" className="size-5" />
              Recent questions
            </button>
            <button
              ref={schemaButton}
              type="button"
              aria-haspopup="dialog"
              onClick={() => setDrawer('schema')}
              className="inline-flex min-h-11 items-center gap-2 rounded-md border-2 border-ink-soft bg-raised px-3 font-medium hover:bg-sage-tint"
            >
              <Table2 aria-hidden="true" className="size-5" />
              Schema
            </button>
          </div>
        )}

        <div className="flex-1 px-4 lg:px-8">
          <h1 className="sr-only">Ask</h1>
          <div role="status" aria-live="polite" className="sr-only">
            {announcement}
          </div>
          {runs.length === 0 ? (
            <EmptyThread onAsk={(q) => submit(q)} />
          ) : (
            <ol aria-label="Answers" className="divide-y divide-sage">
              {runs.map((run, index) => (
                <li
                  key={run.id}
                  ref={index === runs.length - 1 ? lastCard : undefined}
                  className="scroll-mt-20"
                >
                  <AnswerCard run={run} onCancel={cancel} onRetry={(q) => submit(q)} />
                </li>
              ))}
            </ol>
          )}
        </div>

        <div className="sticky bottom-[var(--dock-h,0px)] z-20 border-t border-sage bg-ivory px-4 pb-3 pt-3 lg:px-8">
          <AskInput onSubmit={(q) => submit(q)} isSubmitting={isSubmitting} />
        </div>
      </div>

      {desktop && (
        <aside
          aria-label="Schema"
          className={`sticky top-16 ${panelHeight} shrink-0 self-start overflow-y-auto border-l border-sage bg-sage-tint ${
            schemaCollapsed ? 'w-14' : 'w-80'
          }`}
        >
          <div className="flex items-center justify-between gap-2 px-2 pt-2">
            {!schemaCollapsed && <h2 className="px-2 text-lg font-semibold">Schema</h2>}
            <button
              type="button"
              aria-expanded={!schemaCollapsed}
              aria-controls="schema-panel"
              onClick={() => setSchemaCollapsed((value) => !value)}
              className="inline-flex size-11 items-center justify-center rounded-md hover:bg-raised"
            >
              {schemaCollapsed ? (
                <PanelRightOpen aria-hidden="true" className="size-5" />
              ) : (
                <PanelRightClose aria-hidden="true" className="size-5" />
              )}
              <span className="sr-only">
                {schemaCollapsed ? 'Show schema panel' : 'Hide schema panel'}
              </span>
            </button>
          </div>
          <div id="schema-panel" hidden={schemaCollapsed}>
            {!schemaCollapsed && <SchemaTree />}
          </div>
        </aside>
      )}

      <Modal
        open={!desktop && drawer === 'recent'}
        onClose={closeDrawer}
        title="Recent questions"
        placement="left"
        returnFocusRef={recentButton}
        bodyClassName="bg-sage-tint"
      >
        {recent}
      </Modal>
      <Modal
        open={!desktop && drawer === 'schema'}
        onClose={closeDrawer}
        title="Schema"
        placement="right"
        returnFocusRef={schemaButton}
        bodyClassName="bg-sage-tint"
      >
        <SchemaTree />
      </Modal>
    </div>
  )
}
