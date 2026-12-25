import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { SendHorizontal } from 'lucide-react'
import { Button } from '../../components/ui/Button'

const MAX_LENGTH = 500

export function AskInput({ onSubmit, isSubmitting = false }: { onSubmit: (question: string) => void; isSubmitting?: boolean }) {
  const [value, setValue] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)

  // Grow with the content up to a limit; this only touches the DOM.
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`
  }, [value])

  function send() {
    const question = value.trim()
    if (!question) return
    onSubmit(question)
    setValue('')
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    send()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      send()
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      <div className="flex items-end gap-2">
        <label htmlFor="ask-input" className="sr-only">
          Your question
        </label>
        <textarea
          id="ask-input"
          ref={ref}
          rows={1}
          value={value}
          maxLength={MAX_LENGTH}
          placeholder="Ask a question about your data…"
          aria-describedby="ask-input-hint"
          disabled={isSubmitting}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={handleKeyDown}
          className="block min-h-11 flex-1 resize-none rounded-md border-2 border-ink-soft bg-raised px-3 py-2 text-base disabled:opacity-50"
        />
        <Button
          type="submit"
          disabled={!value.trim() || isSubmitting}
          icon={<SendHorizontal aria-hidden="true" className="size-5" />}
        >
          {isSubmitting ? 'Working…' : 'Ask'}
        </Button>
      </div>
      <p id="ask-input-hint" className="mt-1 hidden text-sm text-ink-soft sm:block">
        Enter to send, Shift+Enter for a new line. Every query is checked before it runs.
      </p>
    </form>
  )
}
