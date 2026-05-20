import { HTMLAttributes, ReactNode, ElementType } from 'react'
import { cn } from '@/lib/utils'

type DisplayHeadingProps = HTMLAttributes<HTMLHeadingElement> & {
  children: ReactNode
  as?: ElementType
  size?: 'sm' | 'md' | 'lg' | 'xl'
}

const SIZES = {
  sm: 'text-3xl md:text-4xl',
  md: 'text-4xl md:text-5xl',
  lg: 'text-5xl md:text-6xl',
  xl: 'text-5xl md:text-7xl'
}

export function DisplayHeading({ children, className, as: As = 'h2', size = 'md', ...rest }: DisplayHeadingProps) {
  const Tag = As as ElementType
  return (
    <Tag
      className={cn(
        'text-display font-medium leading-[1.05] text-foreground',
        SIZES[size],
        className
      )}
      {...rest}
    >
      {children}
    </Tag>
  )
}
