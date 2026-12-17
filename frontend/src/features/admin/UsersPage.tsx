import { useCallback, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Check, ShieldOff, UserCog, UserRoundCheck, X } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { usePreferences } from '../../app/usePreferences'
import { Page, PageHeader } from '../../components/layout/Page'
import { Alert } from '../../components/ui/Alert'
import { AccountStatusBadge } from '../../components/ui/AccountStatusBadge'
import { Button } from '../../components/ui/Button'
import { Modal } from '../../components/ui/Modal'
import { RoleBadge } from '../../components/ui/RoleBadge'
import { SelectField } from '../../components/ui/SelectField'
import { TextAreaField } from '../../components/ui/TextAreaField'
import { TextField } from '../../components/ui/TextField'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePageTitle } from '../../hooks/usePageTitle'
import { useSignOut } from '../../hooks/useSignOut'
import { ACCOUNT_STATUS, ACCOUNT_STATUSES } from '../../lib/accountStatus'
import { ROLE_LABEL } from '../../lib/access'
import { cn } from '../../lib/cn'
import { adminService } from '../../services'
import type { ApprovableRole } from '../../services/adminService'
import type { AccountStatus, Role, UserAccount } from '../../services/types'

type Tab = 'pending' | 'all'
type ActionKind = 'approve' | 'reject' | 'role' | 'deactivate' | 'reactivate'
interface Action {
  kind: ActionKind
  account: UserAccount
}

const ROLE_HELP: Record<Role, string> = {
  analyst: 'Asks questions and uses Schema and History.',
  reviewer: 'Also approves flagged queries and reads the audit log.',
  admin: 'Manages accounts and reads the audit log. Does not run or approve queries.',
}

const MIN_REASON = 10

export function UsersPage() {
  usePageTitle('Users')
  const { user } = useAuth()
  const { formatDateTime } = usePreferences()
  const load = useCallback(() => adminService.listAccounts(), [])
  const { state, reload } = useAsyncData(load)

  const [tab, setTab] = useState<Tab>('pending')
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState<Role | 'none' | 'all'>('all')
  const [statusFilter, setStatusFilter] = useState<AccountStatus | 'all'>('all')
  const [action, setAction] = useState<Action | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const signOut = useSignOut()

  const accounts = useMemo(() => (state.status === 'ready' ? state.data : []), [state])
  const pendingTotal = accounts.filter((a) => a.status === 'pending').length
  const activeAdmins = accounts.filter((a) => a.status === 'active' && a.role === 'admin').length

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    const matches = (a: UserAccount) =>
      !q || a.name.toLowerCase().includes(q) || a.email.toLowerCase().includes(q)
    if (tab === 'pending') {
      return accounts
        .filter((a) => a.status === 'pending' && matches(a))
        .sort((a, b) => a.requestedAt.localeCompare(b.requestedAt))
    }
    return accounts
      .filter(matches)
      .filter(
        (a) => roleFilter === 'all' || (roleFilter === 'none' ? !a.role : a.role === roleFilter),
      )
      .filter((a) => statusFilter === 'all' || a.status === statusFilter)
      .sort((a, b) => a.name.localeCompare(b.name))
  }, [accounts, tab, search, roleFilter, statusFilter])

  const filtered =
    search.trim() !== '' || (tab === 'all' && (roleFilter !== 'all' || statusFilter !== 'all'))

  function open(kind: ActionKind, account: UserAccount, trigger: HTMLElement) {
    returnFocus.current = trigger
    setAction({ kind, account })
  }

  function done(message: string, signedOutSelf: boolean) {
    setAction(null)
    setNotice(message)
    if (signedOutSelf) void signOut()
    else reload()
  }

  return (
    <Page>
      <PageHeader
        title="Users"
        description="Approve or reject access requests and manage who can use QueryPilot. Every action is recorded in the audit log."
      />

      <div aria-live="polite">
        {notice && (
          <Alert tone="success" title={notice} className="mb-4">
            <button
              type="button"
              onClick={() => setNotice(null)}
              className="min-h-11 underline underline-offset-4"
            >
              Dismiss
            </button>
          </Alert>
        )}
      </div>

      <Tabs
        tab={tab}
        onChange={setTab}
        tabs={[
          { id: 'pending', label: `Pending requests (${pendingTotal})` },
          { id: 'all', label: `All users (${accounts.length})` },
        ]}
      />

      <div
        role="tabpanel"
        id={`panel-${tab}`}
        aria-labelledby={`tab-${tab}`}
        tabIndex={0}
        className="mt-4"
      >
        <div
          className={cn(
            'mb-4 grid gap-4',
            tab === 'all' ? 'sm:grid-cols-[minmax(0,1fr)_12rem_12rem]' : 'max-w-md',
          )}
        >
          <TextField
            id="users-search"
            label="Search by name or email"
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          {tab === 'all' && (
            <>
              <SelectField
                id="users-role"
                label="Role"
                value={roleFilter}
                onChange={(event) => setRoleFilter(event.target.value as Role | 'none' | 'all')}
              >
                <option value="all">All roles</option>
                <option value="analyst">{ROLE_LABEL.analyst}</option>
                <option value="reviewer">{ROLE_LABEL.reviewer}</option>
                <option value="admin">{ROLE_LABEL.admin}</option>
                <option value="none">No role yet</option>
              </SelectField>
              <SelectField
                id="users-status"
                label="Status"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value as AccountStatus | 'all')}
              >
                <option value="all">All statuses</option>
                {ACCOUNT_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {ACCOUNT_STATUS[status].label}
                  </option>
                ))}
              </SelectField>
            </>
          )}
        </div>

        {state.status === 'loading' && (
          <p role="status" className="text-ink-soft">
            Loading users…
          </p>
        )}
        {state.status === 'error' && (
          <Alert tone="error" title="Users could not be loaded" role="alert">
            <Button variant="secondary" className="mt-2" onClick={reload}>
              Try again
            </Button>
          </Alert>
        )}

        {state.status === 'ready' && (
          <>
            <p role="status" className="mb-2 text-sm text-ink-soft">
              {visible.length} {visible.length === 1 ? 'account' : 'accounts'}
              {filtered ? ' match your filters' : ''}
            </p>
            {visible.length === 0 ? (
              <div className="border-y border-sage py-8">
                <p className="font-medium">
                  {filtered
                    ? 'No accounts match these filters.'
                    : tab === 'pending'
                      ? 'No pending requests.'
                      : 'No accounts yet.'}
                </p>
                {!filtered && tab === 'pending' && (
                  <p className="mt-1 text-ink-soft">New access requests appear here.</p>
                )}
                {filtered && (
                  <Button
                    variant="secondary"
                    className="mt-3"
                    onClick={() => {
                      setSearch('')
                      setRoleFilter('all')
                      setStatusFilter('all')
                    }}
                  >
                    Clear filters
                  </Button>
                )}
              </div>
            ) : (
              <ul className="divide-y divide-sage border-y border-sage">
                {visible.map((account) => (
                  <AccountRow
                    key={account.id}
                    account={account}
                    isSelf={account.id === user?.id}
                    lastAdmin={account.role === 'admin' && activeAdmins <= 1}
                    formatDateTime={formatDateTime}
                    onAction={open}
                  />
                ))}
              </ul>
            )}
          </>
        )}
      </div>

      <Modal
        open={action !== null}
        onClose={() => setAction(null)}
        title={action ? DIALOG_TITLE[action.kind] : 'Account'}
        placement="center"
        returnFocusRef={returnFocus}
      >
        {action && (
          <ActionForm
            key={`${action.kind}-${action.account.id}`}
            action={action}
            isSelf={action.account.id === user?.id}
            onCancel={() => setAction(null)}
            onDone={done}
          />
        )}
      </Modal>
    </Page>
  )
}

const DIALOG_TITLE: Record<ActionKind, string> = {
  approve: 'Approve access request',
  reject: 'Reject access request',
  role: 'Change role',
  deactivate: 'Deactivate account',
  reactivate: 'Reactivate account',
}

function Tabs({
  tab,
  tabs,
  onChange,
}: {
  tab: Tab
  tabs: Array<{ id: Tab; label: string }>
  onChange: (tab: Tab) => void
}) {
  function onKeyDown(event: KeyboardEvent, index: number) {
    const move = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (!move) return
    event.preventDefault()
    const next = tabs[(index + move + tabs.length) % tabs.length]
    onChange(next.id)
    document.getElementById(`tab-${next.id}`)?.focus()
  }

  return (
    <div
      role="tablist"
      aria-label="Account views"
      className="flex gap-1 border-b-2 border-ink-soft"
    >
      {tabs.map((item, index) => {
        const selected = item.id === tab
        return (
          <button
            key={item.id}
            id={`tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`panel-${item.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(item.id)}
            onKeyDown={(event) => onKeyDown(event, index)}
            className={cn(
              '-mb-0.5 min-h-11 rounded-t-md border-b-4 px-4 text-base hover:bg-sage-tint',
              selected ? 'border-ink font-semibold' : 'border-transparent font-medium',
            )}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}

function AccountRow({
  account,
  isSelf,
  lastAdmin,
  formatDateTime,
  onAction,
}: {
  account: UserAccount
  isSelf: boolean
  lastAdmin: boolean
  formatDateTime: (iso: string) => string
  onAction: (kind: ActionKind, account: UserAccount, trigger: HTMLElement) => void
}) {
  const noteId = useId()
  const button = (
    kind: ActionKind,
    label: string,
    icon: React.ReactNode,
    variant: 'primary' | 'secondary' = 'secondary',
    disabled = false,
  ) => (
    <Button
      variant={variant}
      disabled={disabled}
      aria-describedby={disabled ? noteId : undefined}
      icon={icon}
      onClick={(event) => onAction(kind, account, event.currentTarget)}
    >
      {label}
      <span className="sr-only"> {account.name}</span>
    </Button>
  )

  return (
    <li className="flex flex-col gap-3 py-4 md:flex-row md:items-start md:justify-between md:gap-6">
      <div className="min-w-0 space-y-1.5">
        <p className="font-semibold">
          {account.name}
          {isSelf && (
            <span className="ml-2 rounded border border-ink-soft px-1.5 text-xs font-medium">
              You
            </span>
          )}
        </p>
        <p className="break-all text-sm text-ink-soft">{account.email}</p>
        <p className="flex flex-wrap items-center gap-2">
          {account.role ? (
            <RoleBadge role={account.role} />
          ) : (
            <span className="rounded-md border border-ink-soft px-2 py-0.5 text-sm font-medium">
              No role yet
            </span>
          )}
          <AccountStatusBadge status={account.status} />
        </p>
        <p className="text-sm text-ink-soft">
          Requested {formatDateTime(account.requestedAt)}
          {account.decidedBy &&
            account.decidedBy !== 'Initial setup' &&
            account.decidedAt &&
            account.status !== 'pending' &&
            ` · Decided by ${account.decidedBy}, ${formatDateTime(account.decidedAt)}`}
          {account.deactivatedAt && ` · Deactivated ${formatDateTime(account.deactivatedAt)}`}
        </p>
        <p className="max-w-prose border-l-2 border-sage pl-3 text-sm">
          <span className="font-medium">Reason for access:</span> {account.reason}
        </p>
        {account.rejectionReason && (
          <p className="max-w-prose text-sm text-danger">
            <span className="font-medium">Rejected:</span> {account.rejectionReason}
          </p>
        )}
      </div>

      <div className="flex shrink-0 flex-col items-start gap-2 md:items-end">
        <div className="flex flex-wrap gap-2">
          {account.status === 'pending' && (
            <>
              {button(
                'approve',
                'Approve',
                <Check aria-hidden="true" className="size-5" />,
                'primary',
              )}
              {button('reject', 'Reject', <X aria-hidden="true" className="size-5" />)}
            </>
          )}
          {account.status === 'rejected' &&
            button('approve', 'Approve', <Check aria-hidden="true" className="size-5" />)}
          {account.status === 'active' && (
            <>
              {button(
                'role',
                'Change role',
                <UserCog aria-hidden="true" className="size-5" />,
                'secondary',
                isSelf,
              )}
              {button(
                'deactivate',
                'Deactivate',
                <ShieldOff aria-hidden="true" className="size-5" />,
                'secondary',
                lastAdmin,
              )}
            </>
          )}
          {account.status === 'deactivated' &&
            button(
              'reactivate',
              'Reactivate',
              <UserRoundCheck aria-hidden="true" className="size-5" />,
            )}
        </div>
        {account.status === 'active' && (isSelf || lastAdmin) && (
          <p id={noteId} className="max-w-xs text-sm text-ink-soft md:text-right">
            {isSelf && 'You cannot change your own role. '}
            {lastAdmin && 'This is the last active administrator, so it cannot be deactivated.'}
          </p>
        )}
      </div>
    </li>
  )
}

function ActionForm({
  action,
  isSelf,
  onCancel,
  onDone,
}: {
  action: Action
  isSelf: boolean
  onCancel: () => void
  onDone: (message: string, signedOutSelf: boolean) => void
}) {
  const { kind, account } = action
  const [approveRole, setApproveRole] = useState<ApprovableRole>('analyst')
  const [newRole, setNewRole] = useState<Role>(account.role === 'analyst' ? 'reviewer' : 'analyst')
  const [reason, setReason] = useState('')
  const [touched, setTouched] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const reasonId = useId()

  const reasonError =
    kind === 'reject' && touched && reason.trim().length < MIN_REASON
      ? `Give a reason of at least ${MIN_REASON} characters so the person knows why.`
      : null

  async function confirm() {
    if (kind === 'reject' && reason.trim().length < MIN_REASON) {
      setTouched(true)
      return document.getElementById(reasonId)?.focus()
    }
    setBusy(true)
    setError(null)
    try {
      if (kind === 'approve') {
        await adminService.approve(account.id, approveRole)
        onDone(`${account.name} approved as ${ROLE_LABEL[approveRole].toLowerCase()}.`, false)
      } else if (kind === 'reject') {
        await adminService.reject(account.id, reason)
        onDone(`${account.name}'s request was rejected.`, false)
      } else if (kind === 'role') {
        await adminService.changeRole(account.id, newRole)
        onDone(`${account.name} is now ${ROLE_LABEL[newRole].toLowerCase()}.`, false)
      } else if (kind === 'deactivate') {
        await adminService.deactivate(account.id)
        onDone(`${account.name} was deactivated.`, isSelf)
      } else {
        await adminService.reactivate(account.id)
        onDone(`${account.name} was reactivated.`, false)
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The action could not be completed.')
      setBusy(false)
    }
  }

  const roleOptions = (Object.keys(ROLE_LABEL) as Role[]).filter(
    (role) => kind !== 'role' || role !== account.role,
  )

  return (
    <form
      noValidate
      className="space-y-4 p-4"
      onSubmit={(event) => {
        event.preventDefault()
        void confirm()
      }}
    >
      <p>
        <span className="font-semibold">{account.name}</span>
        <span className="block break-all text-sm text-ink-soft">{account.email}</span>
      </p>

      {error && (
        <Alert tone="error" title="The action was not completed" role="alert">
          {error}
        </Alert>
      )}

      {kind === 'approve' && (
        <>
          <p className="border-l-2 border-sage pl-3 text-sm">
            <span className="font-medium">Reason for access:</span> {account.reason}
          </p>
          <SelectField
            id="approve-role"
            label="Role to give"
            value={approveRole}
            onChange={(event) => setApproveRole(event.target.value as ApprovableRole)}
          >
            <option value="analyst">{ROLE_LABEL.analyst}</option>
            <option value="reviewer">{ROLE_LABEL.reviewer}</option>
          </SelectField>
          <p className="text-sm text-ink-soft">{ROLE_HELP[approveRole]}</p>
        </>
      )}

      {kind === 'reject' && (
        <TextAreaField
          id={reasonId}
          label="Reason for rejecting"
          value={reason}
          error={reasonError}
          hint="The person sees this when they try to sign in."
          onChange={(event) => setReason(event.target.value)}
          onBlur={() => setTouched(true)}
        />
      )}

      {kind === 'role' && (
        <>
          <p className="text-sm text-ink-soft">
            Current role:{' '}
            <span className="font-medium text-ink">
              {account.role ? ROLE_LABEL[account.role] : 'none'}
            </span>
          </p>
          <SelectField
            id="new-role"
            label="New role"
            value={newRole}
            onChange={(event) => setNewRole(event.target.value as Role)}
          >
            {roleOptions.map((role) => (
              <option key={role} value={role}>
                {ROLE_LABEL[role]}
              </option>
            ))}
          </SelectField>
          <p className="text-sm text-ink-soft">{ROLE_HELP[newRole]}</p>
          {(newRole === 'admin' || account.role === 'admin') && (
            <Alert tone="warning" title="This changes who can manage accounts">
              {newRole === 'admin'
                ? 'An administrator can approve, reject, deactivate and change the role of other users.'
                : 'This person will lose access to account management.'}
            </Alert>
          )}
        </>
      )}

      {kind === 'deactivate' && (
        <Alert tone="warning" title="They will no longer be able to sign in">
          {isSelf
            ? 'This is your own account. You will be signed out immediately.'
            : 'Any open session ends at its next check. You can reactivate the account later and the role is kept.'}
        </Alert>
      )}

      {kind === 'reactivate' && (
        <p>
          Sign-in will be restored with the role{' '}
          <span className="font-medium">{account.role ? ROLE_LABEL[account.role] : 'none'}</span>.
        </p>
      )}

      <div className="flex flex-wrap justify-end gap-3">
        <Button variant="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          variant={kind === 'reject' || kind === 'deactivate' ? 'danger' : 'primary'}
          loading={busy}
        >
          {kind === 'approve' && `Approve as ${ROLE_LABEL[approveRole].toLowerCase()}`}
          {kind === 'reject' && 'Reject request'}
          {kind === 'role' && `Change to ${ROLE_LABEL[newRole].toLowerCase()}`}
          {kind === 'deactivate' && 'Deactivate account'}
          {kind === 'reactivate' && 'Reactivate account'}
        </Button>
      </div>
    </form>
  )
}
