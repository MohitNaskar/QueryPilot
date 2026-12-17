import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../../app/useAuth'
import { navItemsFor } from '../../lib/access'
import { cn } from '../../lib/cn'
import { AccountMenu } from './AccountMenu'
import { MobileMenu } from './MobileMenu'

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn(
    'inline-flex min-h-11 items-center border-b-2 px-3 text-base hover:bg-sage-tint',
    isActive ? 'border-ink font-semibold' : 'border-transparent font-medium',
  )

export function Navbar() {
  const { user, status } = useAuth()

  return (
    <header className="sticky top-0 z-30 border-b border-sage bg-ivory">
      <div className="mx-auto flex h-16 w-full max-w-[90rem] items-center justify-between gap-4 px-4 lg:px-6">
        <div className="flex items-center gap-6">
          <Link
            to="/"
            className="inline-flex min-h-11 items-center rounded-md text-xl font-semibold tracking-tight"
          >
            QueryPilot
          </Link>
          {user && (
            <nav aria-label="Main" className="hidden lg:block">
              <ul className="flex items-center gap-1">
                {navItemsFor(user.role).map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} className={linkClass}>
                      {item.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
          )}
        </div>

        {user ? (
          <>
            <div className="hidden lg:block">
              <AccountMenu />
            </div>
            <MobileMenu />
          </>
        ) : (
          status === 'ready' && (
            <NavLink to="/login" className={linkClass}>
              Login
            </NavLink>
          )
        )}
      </div>
    </header>
  )
}
