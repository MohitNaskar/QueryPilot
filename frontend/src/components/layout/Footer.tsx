import { Link } from 'react-router-dom'

const FOOTER_LINKS = [
  { label: 'How it works', to: '/how-it-works' },
  { label: 'Terms of use', to: '/terms' },
  { label: 'Privacy policy', to: '/privacy' },
  { label: 'Contact', to: '/contact' },
] as const

export function Footer() {
  return (
    // Light sage (ivory) text on the dark sage background is 5.7:1, which passes AA at normal size.
    <footer className="border-t-2 border-ink bg-sage-deep text-ivory">
      <div className="mx-auto flex w-full max-w-[90rem] flex-col gap-2 px-4 py-4 md:flex-row md:items-center md:justify-between lg:px-6">
        <p className="font-semibold">QueryPilot · © {new Date().getFullYear()}</p>
        <nav aria-label="Footer">
          <ul className="flex flex-col sm:flex-row sm:flex-wrap sm:gap-x-2">
            {FOOTER_LINKS.map((link) => (
              <li key={link.to}>
                <Link
                  to={link.to}
                  // The default dark focus ring would vanish on this background, so use a light one.
                  className="inline-flex min-h-11 items-center rounded-md px-2 underline underline-offset-4 hover:bg-ivory hover:text-ink focus-visible:outline-ivory"
                >
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </footer>
  )
}
