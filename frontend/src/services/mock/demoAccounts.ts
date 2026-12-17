import type { DemoAccount } from '../types'

// Public, clearly labelled demo credentials for the mock sign-in. They protect nothing.
export const DEMO_PASSWORD = 'demo-password'

export const DEMO_ACCOUNTS: readonly DemoAccount[] = [
  {
    label: 'Demo analyst',
    description: 'Ask, Schema and History.',
    email: 'analyst@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'roles',
  },
  {
    label: 'Demo reviewer',
    description: 'Also Audit log and Approvals.',
    email: 'reviewer@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'roles',
  },
  {
    label: 'Demo admin',
    description: 'Users and Audit log. Does not run or approve queries.',
    email: 'admin@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'roles',
  },
  {
    label: 'Pending account',
    description: 'Correct password, but waiting for admin approval.',
    email: 'pending@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'states',
  },
  {
    label: 'Rejected account',
    description: 'Correct password, but the access request was rejected.',
    email: 'rejected@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'states',
  },
  {
    label: 'Deactivated account',
    description: 'Correct password, but the account was deactivated.',
    email: 'deactivated@demo.querypilot.test',
    password: DEMO_PASSWORD,
    group: 'states',
  },
]
