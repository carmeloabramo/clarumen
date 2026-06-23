import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type PageHeaderProps = HTMLAttributes<HTMLDivElement> & {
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
            <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
              {eyebrow}
            </div>
          )}
          <h1 className="text-display text-2xl md:text-3xl font-medium tracking-tight text-foreground">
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
