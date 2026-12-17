import { Link } from 'react-router-dom'
import { Clock, FlaskConical } from 'lucide-react'
import { Page, PageHeader } from '../components/layout/Page'
import { usePageTitle } from '../hooks/usePageTitle'

type Status = 'prototype' | 'planned'

function StatusTag({ status }: { status: Status }) {
  const Icon = status === 'planned' ? Clock : FlaskConical
  return (
    <span className="inline-flex items-center gap-1 rounded border border-ink-soft px-1.5 text-sm font-medium">
      <Icon aria-hidden="true" className="size-3.5" />
      {status === 'planned' ? 'Planned, not built yet' : 'Prototype screen, mock data'}
    </span>
  )
}

const STEPS: Array<{ title: string; body: string; status: Status }> = [
  {
    title: 'You ask a question',
    body: 'Write it in plain language, for example “Which product category had the highest revenue growth over the last quarter?”. You can see the question box and answer layout today.',
    status: 'prototype',
  },
  {
    title: 'SQL is generated',
    body: 'An AI model drafts a SQL query from your question and the database schema. The model only proposes SQL. It never runs it.',
    status: 'planned',
  },
  {
    title: 'The SQL is validated',
    body: 'Ordinary code, not the AI, parses the SQL and checks it before anything runs: one statement, SELECT only, only approved tables, no unapproved sensitive columns, a row limit, and a cost estimate. Anything that fails is blocked and you are told why.',
    status: 'planned',
  },
  {
    title: 'A reviewer approves when needed',
    body: 'Queries that are expensive or touch sensitive columns wait for a reviewer. The reviewer sees the SQL, the reason it was flagged and the estimated cost, then approves or rejects with a reason.',
    status: 'prototype',
  },
  {
    title: 'The query runs read-only',
    body: 'Approved SQL runs with a database account that can only read, with a row limit and a time limit. If it fails, the system can try a correction, and each correction is validated again.',
    status: 'planned',
  },
  {
    title: 'You get an explanation',
    body: 'You see a plain-language finding first, then a chart and table, then the exact SQL and the query trail that shows what was generated, validated, approved and executed.',
    status: 'prototype',
  },
]

const ACCESS: Array<{ title: string; body: string; status: Status }> = [
  {
    title: 'Requesting access',
    body: 'Anyone can ask for an account. You give your name, work email, a password and why you need access. You do not choose a role. The account stays pending, and you cannot sign in until an administrator approves it. If it is rejected or later deactivated, signing in with the right password tells you so and still keeps you out.',
    status: 'prototype',
  },
  {
    title: 'Analyst',
    body: 'Asks questions and uses Schema and History. Sees only their own past questions.',
    status: 'prototype',
  },
  {
    title: 'Reviewer',
    body: 'Does everything an analyst does, and also approves or rejects flagged queries and reads the query audit log. A reviewer can never approve their own query.',
    status: 'prototype',
  },
  {
    title: 'Administrator',
    body: 'Approves or rejects access requests and chooses the role, changes roles, and deactivates or reactivates accounts. Every one of these actions is written to the audit log. An administrator cannot change their own role, cannot deactivate the last active administrator, and does not run or approve queries.',
    status: 'prototype',
  },
  {
    title: 'Real sign-in and permission checks',
    body: 'Password hashing, secure session cookies, rate limiting, and a role and data-ownership check on every request must be done by the server. The roles above are only mocked in this interface.',
    status: 'planned',
  },
]

const VISUALS: Array<{ title: string; body: string }> = [
  { title: 'Line chart', body: 'For a trend over time, such as revenue by month.' },
  { title: 'Bar chart', body: 'For comparing categories, such as growth by product category.' },
  { title: 'Large number', body: 'For a single value, such as total revenue for a quarter.' },
  {
    title: 'Table only',
    body: 'When a chart would not help, such as a list of individual customers.',
  },
]

const SAFEGUARDS: Array<{ title: string; body: string; status: Status }> = [
  {
    title: 'Safety does not rely on prompts',
    body: 'Instructions to the AI are not a security boundary. Rules are enforced by code and by database permissions.',
    status: 'planned',
  },
  {
    title: 'Read-only access',
    body: 'Only reading data is allowed. Statements that change data, such as DELETE, are blocked.',
    status: 'planned',
  },
  {
    title: 'Limits and timeouts',
    body: 'Every query has a row limit and a time limit so one question cannot overload the database.',
    status: 'planned',
  },
  {
    title: 'Audit trail',
    body: 'Questions, actions and outcomes are logged for review. Passwords and API keys are not stored in the log.',
    status: 'planned',
  },
  {
    title: 'Everything you see is text',
    body: 'SQL and database values are displayed as plain text, never run as page code.',
    status: 'prototype',
  },
]

export function HowItWorksPage() {
  usePageTitle('How it works')
  return (
    <Page narrow>
      <PageHeader
        title="How it works"
        description="The path from a question to an answer, and the safeguards around it."
      />

      <div className="mb-8 rounded-md border border-ink-soft bg-raised p-4">
        <p className="font-semibold">What is real today</p>
        <p className="mt-1 text-ink-soft">
          This is an interface prototype running on mock data. The screens, roles, access requests,
          administration, charts and approvals all work in your browser, but the data is made up and
          resets when the page reloads. No AI model, database or server is connected yet, and
          sign-in is a mock. Each item below is tagged so you can tell what exists from what is
          planned.
        </p>
      </div>

      <h2 className="text-xl font-semibold">From question to answer</h2>
      <ol className="mt-3 divide-y divide-sage border-y border-sage">
        {STEPS.map((step, index) => (
          <li key={step.title} className="flex gap-4 py-4">
            <span
              aria-hidden="true"
              className="flex size-8 shrink-0 items-center justify-center rounded-full border-2 border-ink font-semibold"
            >
              {index + 1}
            </span>
            <div>
              <h3 className="font-semibold">{step.title}</h3>
              <p className="mt-1 text-ink-soft">{step.body}</p>
              <p className="mt-2">
                <StatusTag status={step.status} />
              </p>
            </div>
          </li>
        ))}
      </ol>

      <h2 className="mt-10 text-xl font-semibold">Who can do what</h2>
      <ul className="mt-3 divide-y divide-sage border-y border-sage">
        {ACCESS.map((item) => (
          <li key={item.title} className="py-4">
            <h3 className="font-semibold">{item.title}</h3>
            <p className="mt-1 text-ink-soft">{item.body}</p>
            <p className="mt-2">
              <StatusTag status={item.status} />
            </p>
          </li>
        ))}
      </ul>

      <h2 className="mt-10 text-xl font-semibold">How answers are shown</h2>
      <p className="mt-2 text-ink-soft">
        The finding comes first, in plain words. Then the answer is drawn in the form that fits it.
        Axes are labelled with their units, and the table of exact figures is always available.
      </p>
      <ul className="mt-3 divide-y divide-sage border-y border-sage">
        {VISUALS.map((item) => (
          <li key={item.title} className="py-3">
            <h3 className="font-semibold">{item.title}</h3>
            <p className="mt-1 text-ink-soft">{item.body}</p>
          </li>
        ))}
      </ul>
      <p className="mt-2">
        <StatusTag status="prototype" />
      </p>

      <h2 className="mt-10 text-xl font-semibold">Safeguards</h2>
      <ul className="mt-3 divide-y divide-sage border-y border-sage">
        {SAFEGUARDS.map((item) => (
          <li key={item.title} className="py-4">
            <h3 className="font-semibold">{item.title}</h3>
            <p className="mt-1 text-ink-soft">{item.body}</p>
            <p className="mt-2">
              <StatusTag status={item.status} />
            </p>
          </li>
        ))}
      </ul>

      <p className="mt-8">
        Ready to look around? Go to{' '}
        <Link to="/login" className="underline underline-offset-4">
          sign in
        </Link>
        , ask for access on the{' '}
        <Link to="/signup" className="underline underline-offset-4">
          request access
        </Link>{' '}
        page, or read the{' '}
        <Link to="/privacy" className="underline underline-offset-4">
          draft privacy policy
        </Link>
        .
      </p>
    </Page>
  )
}
