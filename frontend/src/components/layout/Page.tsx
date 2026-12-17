import type { ReactNode } from 'react'
import { cn } from '../../lib/cn'

export function Page({ children, narrow = false }: { children: ReactNode; narrow?: boolean }) {
  return (
    <div className={cn('mx-auto w-full px-4 py-8 lg:px-6', narrow ? 'max-w-3xl' : 'max-w-[90rem]')}>
      {children}
    </div>
  )
}

export function PageHeader({ title, description }: { title: string; description?: ReactNode }) {
  return (
    <header className="mb-6">
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      {description && <p className="mt-2 max-w-prose text-ink-soft">{description}</p>}
    </header>
  )
}
