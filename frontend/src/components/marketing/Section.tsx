import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type SectionProps = HTMLAttributes<HTMLElement> & {
  children: ReactNode
  containerClassName?: string
  size?: 'sm' | 'md' | 'lg'
}

const PADDING = {
  sm: 'py-16 md:py-20',
  md: 'py-20 md:py-28',
  lg: 'py-24 md:py-32'
}

export function Section({ children, className, containerClassName, size = 'md', ...rest }: SectionProps) {
  return (
    <section className={cn('relative', PADDING[size], className)} {...rest}>
      <div className={cn('mx-auto w-full max-w-6xl px-6 md:px-8', containerClassName)}>{children}</div>
    </section>
  )
}
