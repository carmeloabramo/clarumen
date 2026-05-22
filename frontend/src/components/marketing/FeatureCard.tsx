import { HTMLAttributes, ReactNode } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { cn } from '@/lib/utils'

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

const HOVER_EASE = [0.16, 1, 0.3, 1] as const

export function FeatureCard({ icon, title, description, children, className, span = 'default', ...rest }: FeatureCardProps) {
  const reduce = useReducedMotion()
  return (
    <motion.div
      className={cn(reduce ? '' : 'will-change-transform', SPAN[span])}
      {...(reduce ? {} : { whileHover: { y: -2 }, transition: { duration: 0.2, ease: HOVER_EASE } })}
    >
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
    </motion.div>
  )
}
