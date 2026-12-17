import { LegalPage } from './LegalPage'

export function TermsPage() {
  return (
    <LegalPage
      title="Terms of use"
      updated={{ iso: '2026-12-16', text: '16 December 2026' }}
      intro="Draft terms for the QueryPilot prototype."
      sections={[
        {
          id: 'about',
          heading: 'About these terms',
          body: (
            <>
              <p>
                These draft terms describe how QueryPilot is meant to be used. The service is
                operated by [operator name and legal entity to be confirmed].
              </p>
              <p>By using QueryPilot you agree to these terms once they are finalised.</p>
            </>
          ),
        },
        {
          id: 'use',
          heading: 'Using QueryPilot',
          body: (
            <>
              <p>
                QueryPilot lets you ask questions about data you are allowed to see. You agree to
                use it only for that purpose.
              </p>
              <p>
                You must not try to bypass validation, read-only limits, approvals or other
                safeguards, or use QueryPilot to access data you are not authorised to see.
              </p>
            </>
          ),
        },
        {
          id: 'accounts',
          heading: 'Accounts and access',
          body: (
            <p>
              Access depends on your role, such as analyst or reviewer. Keep your sign-in details
              private and tell us if you think your account was used by someone else. [Account rules
              to be completed.]
            </p>
          ),
        },
        {
          id: 'data',
          heading: 'Your questions and data',
          body: (
            <p>
              You are responsible for the questions you enter and for having the right to query the
              connected data. Questions and generated SQL are stored in your history and in audit
              logs. See the privacy policy for details.
            </p>
          ),
        },
        {
          id: 'ai',
          heading: 'AI-generated output',
          body: (
            <p>
              Answers and explanations are produced with the help of an AI model and can be wrong or
              incomplete. Check the SQL and the results before relying on them for important
              decisions. QueryPilot shows the SQL and a query trail so you can do this.
            </p>
          ),
        },
        {
          id: 'changes',
          heading: 'Availability and changes',
          body: (
            <p>
              The service may change, be unavailable or be withdrawn. [Notice period and change
              process to be completed.]
            </p>
          ),
        },
        {
          id: 'liability',
          heading: 'Warranty and liability',
          body: (
            <p>[Warranty disclaimer and limits of liability to be written by legal counsel.]</p>
          ),
        },
        {
          id: 'contact',
          heading: 'Contact',
          body: <p>Questions about these terms can be sent through the Contact page.</p>,
        },
      ]}
    />
  )
}
