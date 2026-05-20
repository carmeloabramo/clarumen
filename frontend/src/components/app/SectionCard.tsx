import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type SectionCardProps = HTMLAttributes<HTMLDivElement> & {
  children: ReactNode
  title?: ReactNode
  description?: ReactNode
  actions?: ReactNode
  padding?: 'sm' | 'md' | 'lg'
}

const PAD = {
  sm: 'p-4',
  md: 'p-5 md:p-6',
  lg: 'p-6 md:p-8'
}

export function SectionCard({
  children,
  title,
  description,
  actions,
  className,
  padding = 'md',
  ...rest
}: SectionCardProps) {
  return (
    <div
      className={cn('rounded-lg border border-hairline bg-card shadow-xs', PAD[padding], className)}
      {...rest}
    >
      {(title || description || actions) && (
        <div className="mb-5 flex items-start justify-between gap-4">
          <div className="min-w-0">
            {title && <h3 className="text-sm font-medium tracking-tight text-foreground">{title}</h3>}
            {description && (
              <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>
            )}
          </div>
          {actions && <div className="shrink-0">{actions}</div>}
        </div>
      )}
      {children}
    </div>
  )
}
