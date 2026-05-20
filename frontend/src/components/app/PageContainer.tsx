import { HTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

type PageContainerProps = HTMLAttributes<HTMLDivElement> & {
  children: ReactNode
  size?: 'sm' | 'md' | 'lg'
}

const MAX = {
  sm: 'max-w-3xl',
  md: 'max-w-5xl',
  lg: 'max-w-6xl'
}

export function PageContainer({ children, className, size = 'lg', ...rest }: PageContainerProps) {
  return (
    <div className={cn('mx-auto w-full px-4 md:px-6 py-8 md:py-10', MAX[size], className)} {...rest}>
      {children}
    </div>
  )
}
