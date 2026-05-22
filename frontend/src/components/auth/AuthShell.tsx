import { Link } from 'react-router-dom'
import { cn } from '@/lib/utils'

type Props = {
  children: React.ReactNode
  wide?: boolean
  className?: string
}

export default function AuthShell({ children, wide = false, className }: Props) {
  return (
    <main className="relative min-h-screen flex items-center justify-center overflow-hidden px-4 py-12 sm:py-16 bg-background">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_50%_35%_at_50%_-10%,hsl(var(--accent))_0%,transparent_70%)] opacity-60"
      />
      <div
        className={cn(
          'relative w-full animate-fade-in-up',
          wide ? 'max-w-md' : 'max-w-sm',
        )}
      >
        <Link
          to="/"
          className="mb-7 flex items-center justify-center gap-2.5 text-[15px] font-medium tracking-tight text-foreground hover:text-primary transition-colors"
        >
          <span
            aria-hidden
            className="inline-block h-[18px] w-[18px] rounded-[5px] bg-primary"
          />
          Clarumen
        </Link>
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
