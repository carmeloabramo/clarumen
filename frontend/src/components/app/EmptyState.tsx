import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

// Omit the native HTML `title` attribute: intersecting it with the custom
// ReactNode prop collapses the type to `string & ReactNode`, which rejects
// any non-string title (fragments, elements).
type EmptyStateProps = Omit<HTMLAttributes<HTMLDivElement>, 'title'> & {
  icon?: ReactNode
  title: ReactNode
  description?: ReactNode
  action?: ReactNode
}

export function EmptyState({ icon, title, description, action, className, ...rest }: EmptyStateProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center text-center rounded-lg border border-dashed border-border bg-card/50 px-6 py-12 md:py-16',
        className
      )}
      {...rest}
    >
      {icon && (
        <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-md bg-muted text-muted-foreground">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-medium tracking-tight text-foreground">{title}</h3>
      {description && (
        <p className="mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">{description}</p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}
