import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { NavLink } from 'react-router-dom'
import { LogOut, Menu, UserCog, X } from 'lucide-react'
import { useAuth } from '../../app/useAuth'
import { useDismiss } from '../../hooks/useDismiss'
import { useFocusTrap } from '../../hooks/useFocusTrap'
import { useSignOut } from '../../hooks/useSignOut'
import { navItemsFor } from '../../lib/access'
import { cn } from '../../lib/cn'
import { Button } from '../ui/Button'
import { RoleBadge } from '../ui/RoleBadge'

const DESKTOP_QUERY = '(min-width: 1024px)'

/** Hamburger menu shown below 1024px. Modal: traps focus, closes on Escape/outside tap/link. */
export function MobileMenu() {
  const { user } = useAuth()
  const signOut = useSignOut()
  const [open, setOpen] = useState(false)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])

  useFocusTrap(panelRef, open, buttonRef)
  useDismiss(open, close, [panelRef])

  useEffect(() => {
    const query = window.matchMedia(DESKTOP_QUERY)
    const onChange = (event: MediaQueryListEvent) => {
      if (event.matches) setOpen(false)
    }
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])

  useEffect(() => {
    if (!open) return
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previous
    }
  }, [open])

  if (!user) return null

  return (
    <div className="lg:hidden">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls="mobile-menu"
        aria-haspopup="dialog"
        onClick={() => setOpen((value) => !value)}
        className="inline-flex size-11 items-center justify-center rounded-md border-2 border-ink-soft bg-raised hover:bg-sage-tint"
      >
        <Menu aria-hidden="true" className="size-6" />
        <span className="sr-only">Menu</span>
      </button>

      {open &&
        createPortal(
          <>
            <div aria-hidden="true" className="fixed inset-0 z-50 bg-ink/50" />
            <div
              ref={panelRef}
              id="mobile-menu"
              role="dialog"
              aria-modal="true"
              aria-label="Main menu"
              tabIndex={-1}
              className="fixed inset-y-0 right-0 z-50 flex h-dvh w-80 max-w-full flex-col overflow-y-auto border-l-2 border-ink bg-raised"
            >
              <div className="flex items-center justify-between border-b border-sage px-4 py-2">
                <span className="font-semibold">Menu</span>
                <button
                  type="button"
                  onClick={close}
                  className="inline-flex size-11 items-center justify-center rounded-md hover:bg-sage-tint"
                >
                  <X aria-hidden="true" className="size-6" />
                  <span className="sr-only">Close menu</span>
                </button>
              </div>

              <nav aria-label="Main" className="px-2 py-3">
                <ul>
                  {navItemsFor(user.role).map((item) => (
                    <li key={item.to}>
                      <NavLink
                        to={item.to}
                        onClick={close}
                        className={({ isActive }) =>
                          cn(
                            'flex min-h-11 items-center border-l-4 px-3 text-base hover:bg-sage-tint',
                            isActive
                              ? 'border-ink bg-sage-tint font-semibold'
                              : 'border-transparent font-medium',
                          )
                        }
                      >
                        {item.label}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </nav>

              <div className="mt-auto border-t border-sage p-4">
                <p className="font-semibold">{user.name}</p>
                <p className="break-all text-sm text-ink-soft">{user.email}</p>
                <div className="mt-2">
                  <RoleBadge role={user.role} />
                </div>
                <NavLink
                  to="/settings"
                  onClick={close}
                  className={({ isActive }) =>
                    cn(
                      'mt-3 flex min-h-11 items-center gap-2 rounded-md px-2 hover:bg-sage-tint',
                      isActive ? 'bg-sage-tint font-semibold' : 'font-medium',
                    )
                  }
                >
                  <UserCog aria-hidden="true" className="size-5" />
                  Profile settings
                </NavLink>
                <Button
                  variant="secondary"
                  className="mt-2 w-full"
                  icon={<LogOut aria-hidden="true" className="size-5" />}
                  onClick={() => {
                    close()
                    void signOut()
                  }}
                >
                  Sign out
                </Button>
              </div>
            </div>
          </>,
          document.body,
        )}
    </div>
  )
}
