import type { ReactNode } from 'react'
import CrescentA from '@/components/CrescentA'
import { cn } from '@/lib/utils'

type Props = {
  children: ReactNode
  wide?: boolean
  className?: string
  /**
   * Optional content rendered below the card (e.g. legal links). Centered,
   * muted, small. Caller owns the inner markup so anchor tags + their hrefs
   * stay co-located with the page that needs them.
   */
  footer?: ReactNode
}

export default function AuthShell({ children, wide = false, className, footer }: Props) {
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
        <div
          className={cn(
            'rounded-2xl border border-hairline bg-card p-8 sm:p-10 shadow-md',
            className,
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
            className="mb-7 flex items-center justify-center gap-2 text-[15px] font-medium tracking-tight text-foreground hover:text-primary transition-colors"
          >
            <CrescentA size={20} />
            Clarumen
          </a>
          {children}
        </div>
        {footer && (
          <div className="mt-6 text-center text-xs text-muted-foreground">{footer}</div>
        )}
      </div>
    </main>
  )
}
