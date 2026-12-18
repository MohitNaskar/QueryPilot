import { LegalPage } from './LegalPage'

export function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy policy"
      updated={{ iso: '2026-12-16', text: '16 December 2026' }}
      intro="Draft privacy policy for the QueryPilot prototype."
      sections={[
        {
          id: 'summary',
          heading: 'Summary',
          body: (
            <p>
              QueryPilot stores the questions you ask and what happened to them so you and reviewers
              can check answers. Your questions and details about the database schema are sent to
              Google Gemini to generate SQL. The data controller is [to be confirmed].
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
                involved. Passwords and API keys are not recorded.
              </li>
              <li>Messages sent through the Contact form. [Handling to be confirmed.]</li>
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
              <li>[Any other purposes to be confirmed.]</li>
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
            <>
              <p>These periods are draft proposals and must be confirmed:</p>
              <ul className="list-disc space-y-1 pl-6">
                <li>Query history: [90 days, proposed].</li>
                <li>Audit logs: [12 months, proposed].</li>
                <li>Account details: [while the account is active, proposed].</li>
                <li>Contact messages: not stored in this prototype.</li>
              </ul>
            </>
          ),
        },
        {
          id: 'security',
          heading: 'Security',
          body: (
            <p>
              Safeguards are described on the How it works page. Most are planned and not built yet.
              [Actual security measures to be documented once implemented.]
            </p>
          ),
        },
        {
          id: 'rights',
          heading: 'Your choices and rights',
          body: (
            <p>
              [Rights to access, correct or delete data depend on location and are to be completed.]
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
