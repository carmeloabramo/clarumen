import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

// Omit the native `title` attribute: HTMLAttributes<HTMLDivElement>
// types it as `string`, and the intersection silently narrowed our
// declared `title: ReactNode` to string-only — surfaced when the P1
// session view passed a JSX title (inline rename control).
type PageHeaderProps = Omit<HTMLAttributes<HTMLDivElement>, 'title'> & {
  title: ReactNode
  description?: ReactNode
  eyebrow?: ReactNode
  breadcrumb?: ReactNode
  actions?: ReactNode
  divider?: boolean
}

export function PageHeader({
  title,
  description,
  eyebrow,
  breadcrumb,
  actions,
  divider = true,
  className,
  ...rest
}: PageHeaderProps) {
  return (
    <div className={cn('mb-8 md:mb-10', divider && 'pb-6 md:pb-8 border-b border-hairline', className)} {...rest}>
      {breadcrumb && <div className="mb-3 text-xs text-muted-foreground">{breadcrumb}</div>}
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="min-w-0">
          {eyebrow && (
            <div className="mb-2 eyebrow">
              {eyebrow}
            </div>
          )}
          {/* Slice C: page titles ride the t-title tier (30/600) — v1's
              24-30px font-medium was the largest type in the app and only
              ~1.3x body, inside a single type-scale step. */}
          <h1 className="t-title text-foreground">
            {title}
          </h1>
          {description && (
            <p className="mt-2 text-pretty text-sm md:text-base leading-relaxed text-muted-foreground">
              {description}
            </p>
          )}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </div>
    </div>
  )
}
