import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type EyebrowProps = HTMLAttributes<HTMLSpanElement> & {
  children: ReactNode
  tone?: 'muted' | 'primary'
}

export function Eyebrow({ children, className, tone = 'muted', ...rest }: EyebrowProps) {
  return (
    <span
      className={cn(
        'inline-block text-[11px] font-medium uppercase tracking-[0.14em]',
        tone === 'muted' ? 'text-muted-foreground' : 'text-primary',
        className
      )}
      {...rest}
    >
      {children}
    </span>
  )
}
