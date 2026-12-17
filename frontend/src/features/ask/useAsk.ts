import { useContext } from 'react'
import { AskContext, type AskContextValue } from './askContext'

export function useAsk(): AskContextValue {
  const value = useContext(AskContext)
  if (!value) throw new Error('useAsk must be used inside <AskProvider>')
  return value
}
