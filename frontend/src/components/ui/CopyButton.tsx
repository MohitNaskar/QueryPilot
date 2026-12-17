import { useEffect, useRef, useState } from 'react'
import { Check, Copy, TriangleAlert } from 'lucide-react'
import { Button } from './Button'

export function CopyButton({ text, label = 'Copy SQL' }: { text: string; label?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => () => clearTimeout(timer.current), [])

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('failed')
    }
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setState('idle'), 2500)
  }

  const Icon = state === 'copied' ? Check : state === 'failed' ? TriangleAlert : Copy
  return (
    <>
      <Button
        variant="secondary"
        onClick={() => void copy()}
        icon={<Icon aria-hidden="true" className="size-4" />}
      >
        {state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : label}
      </Button>
      <span role="status" className="sr-only">
        {state === 'copied' && 'Copied to clipboard'}
        {state === 'failed' && 'Copy failed. Select the text and copy it manually.'}
      </span>
    </>
  )
}
