import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { HoverLift } from '@/components/motion'

type FeatureCardProps = HTMLAttributes<HTMLDivElement> & {
  icon?: ReactNode
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  span?: 'default' | 'wide' | 'tall'
}

const SPAN = {
  default: '',
  wide: 'md:col-span-2',
  tall: 'md:row-span-2'
}

export function FeatureCard({ icon, title, description, children, className, span = 'default', ...rest }: FeatureCardProps) {
  return (
    <HoverLift className={SPAN[span]}>
      <div
        className={cn(
          'group relative h-full rounded-lg border border-hairline bg-card p-6 md:p-7 shadow-xs transition-colors',
          'hover:border-border-strong',
          className
        )}
        {...rest}
      >
        {icon && (
          <div className="mb-5 inline-flex h-9 w-9 items-center justify-center rounded-md bg-primary/8 text-primary">
            {icon}
          </div>
        )}
        <h3 className="text-base font-medium tracking-tight text-foreground">{title}</h3>
        {description && (
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{description}</p>
        )}
        {children}
      </div>
    </HoverLift>
  )
}
