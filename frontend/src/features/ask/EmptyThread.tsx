import { Link } from 'react-router-dom'
import { queryService } from '../../services'

export function EmptyThread({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <section aria-labelledby="empty-heading" className="py-10">
      <h2 id="empty-heading" className="text-2xl font-semibold tracking-tight">
        Ask your first question
      </h2>
      <p className="mt-2 max-w-prose text-ink-soft">
        Write a question in plain language. Each answer shows the finding first, then the SQL that
        ran and whether it was checked before it ran.
      </p>
      <h3 className="mt-6 font-semibold">Try an example</h3>
      <ul className="mt-2 max-w-prose divide-y divide-sage border-y border-sage">
        {queryService.exampleQuestions.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => onAsk(question)}
              className="min-h-11 w-full py-3 text-left hover:bg-sage-tint"
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
      <Link
        to="/schema"
        className="mt-4 inline-flex min-h-11 items-center underline underline-offset-4"
      >
        Browse the schema to see what you can ask about
      </Link>
    </section>
  )
}
