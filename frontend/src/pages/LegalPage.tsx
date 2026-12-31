import type { ReactNode } from 'react'
import { Page, PageHeader } from '../components/layout/Page'
import { Alert } from '../components/ui/Alert'
import { usePageTitle } from '../hooks/usePageTitle'

export interface LegalSection {
  id: string
  heading: string
  body: ReactNode
}

interface LegalPageProps {
  title: string
  updated: { iso: string; text: string }
  intro: string
  draft?: boolean
  sections: LegalSection[]
}

/** Shared layout for legal pages. Set draft={false} to hide the placeholder warning. */
export function LegalPage({ title, updated, intro, draft = true, sections }: LegalPageProps) {
  usePageTitle(title)
  return (
    <Page narrow>
      <PageHeader title={title} description={intro} />
      {draft && (
        <Alert tone="warning" title="Draft placeholder, needs legal review">
          This text is a placeholder written for the prototype. It is not legal advice and has not
          been reviewed by a lawyer. Items in [square brackets] are undecided and must be completed
          before any real use.
        </Alert>
      )}
      <p className="mt-4 text-sm text-ink-soft">
        Last updated: <time dateTime={updated.iso}>{updated.text}</time>
        {draft && ' (draft)'}
      </p>

      <nav aria-label="Table of contents" className="mt-6 border-y border-sage py-4">
        <h2 className="font-semibold">Contents</h2>
        <ol className="mt-2 list-decimal pl-6">
          {sections.map((section) => (
            <li key={section.id}>
              <a
                href={`#${section.id}`}
                className="inline-flex min-h-11 items-center underline underline-offset-4"
              >
                {section.heading}
              </a>
            </li>
          ))}
        </ol>
      </nav>

      <div className="mt-6 space-y-8">
        {sections.map((section, index) => (
          <section
            key={section.id}
            id={section.id}
            aria-labelledby={`${section.id}-h`}
            className="scroll-mt-20"
          >
            <h2 id={`${section.id}-h`} className="text-xl font-semibold">
              {index + 1}. {section.heading}
            </h2>
            <div className="mt-2 space-y-3 text-ink-soft">{section.body}</div>
          </section>
        ))}
      </div>
    </Page>
  )
}
