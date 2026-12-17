import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { RUN_STATUS } from '../../lib/runStatus'
import { queryService } from '../../services'
import type { QueryRun, ScenarioId } from '../../services/types'
import { AskContext, type AskContextValue } from './askContext'

/** Holds the answer thread so it survives navigation. Mount with a per-user `key`. */
export function AskProvider({ children }: { children: ReactNode }) {
  const [runs, setRuns] = useState<QueryRun[]>([])
  const [announcement, setAnnouncement] = useState('')
  const controllers = useRef(new Map<string, AbortController>())
  const statuses = useRef(new Map<string, QueryRun['status']>())

  const upsert = useCallback((run: QueryRun, addIfMissing: boolean) => {
    const known = statuses.current.get(run.id)
    if (known === undefined && !addIfMissing) return
    statuses.current.set(run.id, run.status)
    if (known && known !== run.status && run.status !== 'running') {
      setAnnouncement(`${RUN_STATUS[run.status].label}: ${run.question}`)
    }
    setRuns((previous) => {
      const index = previous.findIndex((r) => r.id === run.id)
      if (index === -1) return [...previous, run]
      const next = [...previous]
      next[index] = run
      return next
    })
  }, [])

  // Picks up changes made elsewhere, such as a reviewer approving a waiting query.
  useEffect(() => queryService.subscribe((run) => upsert(run, false)), [upsert])

  const submit = useCallback(
    (question: string, scenario?: ScenarioId) => {
      const trimmed = question.trim()
      if (!trimmed) return
      const runId = crypto.randomUUID()
      const controller = new AbortController()
      controllers.current.set(runId, controller)
      queryService
        .submitQuestion(trimmed, { runId, signal: controller.signal, scenario }, (run) =>
          upsert(run, true),
        )
        .catch(() => setAnnouncement('The question could not be sent. Try again.'))
        .finally(() => controllers.current.delete(runId))
    },
    [upsert],
  )

  const cancel = useCallback((runId: string) => controllers.current.get(runId)?.abort(), [])

  const clear = useCallback(() => {
    controllers.current.forEach((controller) => controller.abort())
    statuses.current.clear()
    setRuns([])
    setAnnouncement('')
  }, [])

  const value = useMemo<AskContextValue>(
    () => ({ runs, submit, cancel, clear, announcement }),
    [runs, submit, cancel, clear, announcement],
  )

  return <AskContext.Provider value={value}>{children}</AskContext.Provider>
}
