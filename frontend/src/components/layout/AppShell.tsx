import { useEffect, useRef } from 'react'
import { Outlet, ScrollRestoration, useLocation } from 'react-router-dom'
import { DemoControls } from './DemoControls'
import { Footer } from './Footer'
import { Navbar } from './Navbar'

export function AppShell() {
  const { pathname } = useLocation()
  const mainRef = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)

  // Move focus to the page content after in-app navigation so keyboard and screen reader
  // users land on the new screen instead of the old link.
  useEffect(() => {
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      mainRef.current?.focus({ preventScroll: true })
    }
  }, [pathname])

  return (
    // The page reserves the Demo dock's height (--dock-h) so the dock never covers content.
    <div className="flex min-h-dvh flex-col pb-[var(--dock-h,0px)]">
      <a
        href="#main-content"
        className="sr-only rounded-md bg-ink px-4 py-2 text-ivory focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50"
      >
        Skip to main content
      </a>
      <Navbar />
      <main id="main-content" ref={mainRef} tabIndex={-1} className="flex-1 focus:outline-none">
        <Outlet />
      </main>
      <Footer />
      <DemoControls />
      <ScrollRestoration />
    </div>
  )
}
