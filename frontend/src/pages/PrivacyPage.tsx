import { LegalPage } from './LegalPage'

export function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy policy"
      updated={{ iso: '2027-01-01', text: '1 January 2027' }}
      intro="How QueryPilot collects, uses and protects your data."
      draft={false}
      sections={[
        {
          id: 'summary',
          heading: 'Summary',
          body: (
            <p>
              QueryPilot stores the questions you ask and what happened to them so you and reviewers
              can track answers. Your questions and schema details are sent to Google Gemini to
              generate SQL. The data controller is the person or organisation that deployed this
              QueryPilot instance.
            </p>
          ),
        },
        {
          id: 'collected',
          heading: 'What data is collected',
          body: (
            <ul className="list-disc space-y-1 pl-6">
              <li>Account details: name, email address and role.</li>
              <li>Questions you type and the SQL generated for them.</li>
              <li>
                Query history: each question, its status, the query trail and the results shown to
                you.
              </li>
              <li>
                Audit logs: time, user, question, action, status, rows returned and the SQL
                involved. Passwords and API keys are never recorded.
              </li>
              <li>
                Messages sent through the Contact form are routed directly to our inbox and are not
                stored in QueryPilot&apos;s database.
              </li>
            </ul>
          ),
        },
        {
          id: 'use',
          heading: 'How the data is used',
          body: (
            <ul className="list-disc space-y-1 pl-6">
              <li>To answer your questions and show your history.</li>
              <li>To enforce safeguards such as validation and reviewer approval.</li>
              <li>To keep an audit trail for security and accountability.</li>
            </ul>
          ),
        },
        {
          id: 'gemini',
          heading: 'Google Gemini',
          body: (
            <>
              <p>
                To generate SQL, QueryPilot sends your question and schema details (table and
                column names and types) to Google Gemini, a service provided by Google.
              </p>
              <p>
                After a query runs, up to five rows of non-sensitive results may also be sent to
                Gemini to generate a plain-language summary of the answer. Sensitive queries —
                those that touch personal data such as names, email addresses or cost information
                — are never executed without a reviewer&apos;s approval, and their results are
                not retained in our database.
              </p>
            </>
          ),
        },
        {
          id: 'retention',
          heading: 'How long data is kept',
          body: (
            <ul className="list-disc space-y-1 pl-6">
              <li>Query history: up to 90 days.</li>
              <li>Audit logs: up to 12 months.</li>
              <li>Account details: while the account is active.</li>
              <li>Contact messages: not stored in QueryPilot&apos;s database.</li>
            </ul>
          ),
        },
        {
          id: 'security',
          heading: 'Security',
          body: (
            <p>
              Passwords are hashed using Argon2id and are never stored or logged in plain text.
              Access to data is restricted by role, and queries that touch personal information
              require reviewer approval before they run. All connections use HTTPS and
              authentication uses HTTP-only cookies. Generated SQL is validated against the
              connected schema before it is executed and is never run directly from the AI
              model&apos;s output. The database account used for queries has read-only access.
            </p>
          ),
        },
        {
          id: 'rights',
          heading: 'Your choices and rights',
          body: (
            <p>
              You can ask us to access, correct or delete information we hold about you. If you
              access QueryPilot through your employer or another organisation, contact your
              administrator. For other queries, use the Contact page.
            </p>
          ),
        },
        {
          id: 'contact',
          heading: 'Contact',
          body: <p>Privacy questions can be sent through the Contact page.</p>,
        },
      ]}
    />
  )
}
