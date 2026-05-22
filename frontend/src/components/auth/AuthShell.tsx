import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

type Props = {
  children: ReactNode
  wide?: boolean
  className?: string
}

export default function AuthShell({ children, wide = false, className }: Props) {
  return (
    <main className="relative min-h-screen flex items-center justify-center overflow-hidden px-4 py-12 sm:py-16 bg-background">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_50%_35%_at_50%_-10%,hsl(var(--accent))_0%,transparent_70%)] opacity-60 dark:opacity-80"
      />
      <div
        className={cn(
          'relative w-full animate-fade-in-up',
          wide ? 'max-w-md' : 'max-w-sm',
        )}
      >
        {/*
          Plain <a href="/"> not <Link to="/"> — auth shell wraps in-flight
          flow states (verify token exchange, magic-link sent waiting). A
          client-side nav would silently abandon a pending fetch; a full
          reload aborts the fetch cleanly and resets state.
        */}
        <a
          href="/"
          className="mb-7 flex items-center justify-center gap-2.5 text-[15px] font-medium tracking-tight text-foreground hover:text-primary transition-colors"
        >
          <span
            aria-hidden
            className="inline-block h-[18px] w-[18px] rounded-[5px] bg-primary"
          />
          Clarumen
        </a>
        <div
          className={cn(
            'rounded-2xl border border-hairline bg-card p-8 sm:p-10 shadow-md',
            className,
          )}
        >
          {children}
        </div>
      </div>
    </main>
  )
}
