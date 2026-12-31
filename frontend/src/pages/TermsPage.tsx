import { LegalPage } from './LegalPage'

export function TermsPage() {
  return (
    <LegalPage
      title="Terms of use"
      updated={{ iso: '2027-01-01', text: '1 January 2027' }}
      intro="The rules for using QueryPilot."
      draft={false}
      sections={[
        {
          id: 'about',
          heading: 'About these terms',
          body: (
            <>
              <p>
                These terms describe how QueryPilot may be used. The service is operated as a
                prototype for demonstration and evaluation purposes.
              </p>
              <p>By using QueryPilot you agree to these terms.</p>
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
              Access depends on your role — analyst or reviewer. Each account is personal and may
              not be shared. Keep your sign-in details private and notify us immediately if you
              believe your account has been accessed by someone else. Accounts may be deactivated
              if they are no longer needed or if these terms are breached.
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
              Answers and explanations are produced with the help of an AI model and can be wrong
              or incomplete. Check the SQL and the results before relying on them for important
              decisions. QueryPilot shows the SQL and a query trail so you can do this.
            </p>
          ),
        },
        {
          id: 'changes',
          heading: 'Availability and changes',
          body: (
            <p>
              QueryPilot is a prototype and may change, be unavailable or be withdrawn at any
              time. We will try to give reasonable notice of significant changes where possible.
            </p>
          ),
        },
        {
          id: 'liability',
          heading: 'Warranty and liability',
          body: (
            <p>
              QueryPilot is provided as a prototype, without warranty of any kind. We do not
              guarantee that the service will be accurate, complete, uninterrupted or error-free.
              Use it as a tool to assist with data analysis, not as the sole basis for decisions.
              To the extent permitted by law, we are not liable for any loss or damage arising
              from your use of the service.
            </p>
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
