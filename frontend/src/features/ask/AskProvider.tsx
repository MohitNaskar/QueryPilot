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
      const clientRunId = crypto.randomUUID()
      const controller = new AbortController()
      controllers.current.set(clientRunId, controller)

      // Show a card instantly so the user knows their click registered.
      statuses.current.set(clientRunId, 'running')
      setRuns((prev) => [
        ...prev,
        {
          id: clientRunId,
          question: trimmed,
          askedById: '',
          askedByName: '',
          createdAt: new Date().toISOString(),
          status: 'running',
          attempts: [],
          trail: [],
        },
      ])

      let serverRunId: string | null = null

      queryService
        .submitQuestion(trimmed, { runId: clientRunId, signal: controller.signal, scenario }, (run) => {
          if (serverRunId === null) {
            // First real update: swap the optimistic card out for the real one atomically.
            serverRunId = run.id
            controllers.current.set(run.id, controller)
            controllers.current.delete(clientRunId)
            statuses.current.delete(clientRunId)
            statuses.current.set(run.id, run.status)
            setRuns((prev) => {
              const without = prev.filter((r) => r.id !== clientRunId)
              const idx = without.findIndex((r) => r.id === run.id)
              if (idx !== -1) {
                const next = [...without]
                next[idx] = run
                return next
              }
              return [...without, run]
            })
          } else {
            upsert(run, true)
          }
        })
        .catch((err: unknown) => {
          // AbortError means the user deliberately cancelled — not an error worth announcing.
          if (err instanceof DOMException && err.name === 'AbortError') return
          setRuns((prev) => prev.filter((r) => r.id !== clientRunId))
          statuses.current.delete(clientRunId)
          setAnnouncement('The question could not be sent. Try again.')
        })
        .finally(() => {
          controllers.current.delete(clientRunId)
          if (serverRunId) controllers.current.delete(serverRunId)
        })
    },
    [upsert],
  )

  const cancel = useCallback((runId: string) => {
    controllers.current.get(runId)?.abort()
    queryService.cancelRun(runId)
      .then((run) => upsert(run, false))
      .catch(() => {
        // Cancel failed — the run may have already finished before we got here.
        // Fetch the actual final status so the UI doesn't stay stuck on "Cancelling…".
        queryService.getRun(runId)
          .then((run) => { if (run) upsert(run, false) })
          .catch(() => {})
      })
  }, [upsert])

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
