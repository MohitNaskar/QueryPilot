import { useRef, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { ChevronDown, LogOut, UserCog } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { useDismiss } from '../../hooks/useDismiss'
import { useSignOut } from '../../hooks/useSignOut'
import { cn } from '../../lib/cn'
import { Button } from '../ui/Button'
import { RoleBadge } from '../ui/RoleBadge'

/** Desktop account menu: a disclosure button with the signed-in user and Sign out. */
export function AccountMenu() {
  const { user } = useAuth()
  const signOut = useSignOut()
  const [open, setOpen] = useState(false)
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

  if (!user) return null

  return (
    <div
      className="relative"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
      }}
    >
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls="account-menu"
        onClick={() => setOpen((value) => !value)}
        className={cn(
          'inline-flex min-h-11 items-center gap-2 rounded-md border-2 border-transparent px-3 font-medium hover:bg-sage-tint',
          open && 'bg-sage-tint',
        )}
      >
        <span className="max-w-40 truncate">{user.name}</span>
        <ChevronDown aria-hidden="true" className="size-4" />
        <span className="sr-only">account menu</span>
      </button>

      {open && (
        <div
          ref={panelRef}
          id="account-menu"
          className="absolute right-0 top-full z-40 mt-2 w-72 rounded-md border-2 border-ink bg-raised p-4"
        >
          <p className="font-semibold">{user.name}</p>
          <p className="break-all text-sm text-ink-soft">{user.email}</p>
          <div className="mt-2">
            <RoleBadge role={user.role} />
          </div>
          <div className="mt-4 space-y-2 border-t border-sage pt-4">
            <NavLink
              to="/settings"
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                cn(
                  'flex min-h-11 items-center gap-2 rounded-md px-2 hover:bg-sage-tint',
                  isActive && 'bg-sage-tint font-semibold',
                )
              }
            >
              <UserCog aria-hidden="true" className="size-5" />
              Profile settings
            </NavLink>
            <Button
              variant="secondary"
              className="w-full"
              icon={<LogOut aria-hidden="true" className="size-5" />}
              onClick={() => void signOut()}
            >
              Sign out
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
