import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { Eraser, FlaskConical, LogOut, Play, TimerOff, UserRoundCog, Users } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { demoControlsEnabled } from '../../config'
import { useAsk } from '../../features/ask/useAsk'
import { useDismiss } from '../../hooks/useDismiss'
import { useSignOut } from '../../hooks/useSignOut'
import { ROLE_LABEL, homePath } from '../../lib/access'
import { profileService, queryService } from '../../services'
import { Button } from '../ui/Button'

/** "Demo reviewer" becomes "Reviewer". */
const roleName = (label: string) => {
  const name = label.replace('Demo ', '')
  return name.charAt(0).toUpperCase() + name.slice(1)
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function Toggle({
  label,
  checked,
  onChange,
}: {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
}) {
  return (
    <label className="flex min-h-11 items-center gap-2">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="size-5"
      />
      {label}
    </label>
  )
}

/** Publishes the dock height as --dock-h so the page can reserve exactly that much space. */
function useDockHeight(enabled: boolean) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const root = document.documentElement
    const dock = ref.current
    if (!enabled || !dock) return
    const update = () => root.style.setProperty('--dock-h', `${dock.offsetHeight}px`)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(dock)
    return () => {
      observer.disconnect()
      root.style.removeProperty('--dock-h')
    }
  }, [enabled])
  return ref
}

/**
 * Demo controls live in a slim dock at the bottom of the screen instead of floating over the
 * page. The page reserves the dock's height (--dock-h), and the Ask question bar sticks above
 * it, so the button and its panel never cover content, inputs or the footer at any width.
 */
export function DemoControls() {
  const { user, signIn, simulateSessionExpiry, demoAccounts } = useAuth()
  const { submit, clear } = useAsk()
  const signOut = useSignOut()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failContact, setFailContact] = useState(false)
  const [failSave, setFailSave] = useState(false)
  const dockRef = useDockHeight(demoControlsEnabled)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  useDismiss(
    open,
    (reason) => {
      setOpen(false)
      if (reason === 'escape') triggerRef.current?.focus()
    },
    [triggerRef, panelRef],
  )

  if (!demoControlsEnabled) return null

  async function signInAs(email: string, password: string) {
    setBusy(true)
    try {
      const next = await signIn({ email, password })
      setOpen(false)
      // Land on the new role's own starting screen rather than a page it may not have.
      navigate(homePath(next.role))
    } finally {
      setBusy(false)
    }
  }

  const roleAccounts = demoAccounts.filter((account) => account.group === 'roles')
  const otherAccounts = roleAccounts.filter((account) => account.email !== user?.email)

  return (
    <div
      ref={dockRef}
      className="fixed inset-x-0 bottom-0 z-40 border-t-2 border-ink bg-raised pb-[env(safe-area-inset-bottom)]"
    >
      {open && (
        <div
          ref={panelRef}
          id="demo-controls-panel"
          role="region"
          aria-label="Demo controls"
          className="max-h-[min(24rem,40dvh)] overflow-y-auto border-b border-sage"
        >
          <div className="mx-auto grid w-full max-w-[90rem] gap-x-8 gap-y-5 p-4 md:grid-cols-3 lg:px-6">
            <div className="space-y-5">
              <Section title="Session">
                {user ? (
                  <>
                    <p className="text-sm text-ink-soft">
                      Signed in as {user.name} ({ROLE_LABEL[user.role]})
                    </p>
                    {otherAccounts.map((account) => (
                      <Button
                        key={account.email}
                        variant="secondary"
                        className="w-full"
                        loading={busy}
                        icon={<UserRoundCog aria-hidden="true" className="size-5" />}
                        onClick={() => void signInAs(account.email, account.password)}
                      >
                        Switch to {roleName(account.label)}
                      </Button>
                    ))}
                    <Button
                      variant="secondary"
                      className="w-full"
                      icon={<TimerOff aria-hidden="true" className="size-5" />}
                      onClick={() => {
                        setOpen(false)
                        simulateSessionExpiry()
                      }}
                    >
                      Expire session
                    </Button>
                    <Button
                      variant="secondary"
                      className="w-full"
                      icon={<LogOut aria-hidden="true" className="size-5" />}
                      onClick={() => {
                        setOpen(false)
                        void signOut()
                      }}
                    >
                      Sign out
                    </Button>
                  </>
                ) : (
                  roleAccounts.map((account) => (
                    <Button
                      key={account.email}
                      variant="secondary"
                      className="w-full"
                      loading={busy}
                      onClick={() => void signInAs(account.email, account.password)}
                    >
                      Sign in as {roleName(account.label)}
                    </Button>
                  ))
                )}
              </Section>

              <Section title="Mock failures">
                <Toggle
                  label="Next contact message fails"
                  checked={failContact}
                  onChange={(checked) => {
                    setFailContact(checked)
                    queryService.setFailNextContact?.(checked)
                  }}
                />
                <Toggle
                  label="Next settings save fails"
                  checked={failSave}
                  onChange={(checked) => {
                    setFailSave(checked)
                    profileService.setFailNextSave?.(checked)
                  }}
                />
              </Section>
            </div>

            {user && user.role === 'admin' && (
              <div className="md:col-span-2">
                <Section title="Admin">
                  <p className="text-sm text-ink-soft">
                    Administrators manage accounts and read the audit log. They do not run or
                    approve queries, so there are no Ask states here. Open Users to approve the
                    pending requests, or switch to the analyst or reviewer to see Ask.
                  </p>
                  <Button
                    variant="secondary"
                    className="w-full justify-start sm:w-auto"
                    icon={<Users aria-hidden="true" className="size-4 shrink-0" />}
                    onClick={() => {
                      setOpen(false)
                      navigate('/admin/users')
                    }}
                  >
                    Open Users
                  </Button>
                </Section>
              </div>
            )}

            {user && user.role !== 'admin' && (
              <div className="md:col-span-2">
                <Section title="Ask: show a state">
                  <div className="grid gap-2 sm:grid-cols-2">
                    {queryService.demoScenarios?.map((scenario) => (
                      <Button
                        key={scenario.id}
                        variant="secondary"
                        className="w-full justify-start text-left"
                        icon={<Play aria-hidden="true" className="size-4 shrink-0" />}
                        onClick={() => {
                          setOpen(false)
                          navigate('/ask')
                          submit(scenario.question, scenario.id)
                        }}
                      >
                        {scenario.label}
                      </Button>
                    ))}
                    <Button
                      variant="secondary"
                      className="w-full justify-start"
                      icon={<Eraser aria-hidden="true" className="size-4 shrink-0" />}
                      onClick={() => {
                        setOpen(false)
                        clear()
                        navigate('/ask')
                      }}
                    >
                      Empty state (clear thread)
                    </Button>
                  </div>
                  {user.role === 'reviewer' && (
                    <p className="text-sm text-ink-soft">
                      To review a waiting query, trigger “Waiting for approval” as the analyst,
                      switch to the reviewer and open Approvals.
                    </p>
                  )}
                </Section>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="mx-auto flex min-h-14 w-full max-w-[90rem] items-center justify-between gap-3 px-4 lg:px-6">
        <p className="hidden items-center gap-2 text-sm text-ink-soft sm:flex">
          <span className="rounded border border-ink px-1.5 text-xs font-semibold tracking-wide text-ink">
            DEMO
          </span>
          Mock data only. Not part of the product.
        </p>
        <button
          ref={triggerRef}
          type="button"
          aria-expanded={open}
          aria-controls="demo-controls-panel"
          onClick={() => setOpen((value) => !value)}
          className="ml-auto inline-flex min-h-11 items-center gap-2 rounded-md border-2 border-ink bg-raised px-3 font-medium hover:bg-sage-tint"
        >
          <FlaskConical aria-hidden="true" className="size-5" />
          Demo controls
        </button>
      </div>
    </div>
  )
}
