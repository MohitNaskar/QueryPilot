import { createContext } from 'react'
import type { QueryRun, ScenarioId } from '../../services/types'

export interface AskContextValue {
  runs: QueryRun[]
  /** Starts a question. `scenario` is demo-only. */
  submit: (question: string, scenario?: ScenarioId) => void
  cancel: (runId: string) => void
  clear: () => void
  /** Polite screen reader message for the latest finished run. */
  announcement: string
}

export const AskContext = createContext<AskContextValue | null>(null)
