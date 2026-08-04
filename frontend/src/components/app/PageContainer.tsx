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
    // Slice B: roomier rhythm inside the sidebar shell's content column
    // (the rail replaced the top bar, so pages own their vertical air).
    <div className={cn('mx-auto w-full px-4 md:px-10 py-8 md:py-12', MAX[size], className)} {...rest}>
      {children}
    </div>
  )
}
