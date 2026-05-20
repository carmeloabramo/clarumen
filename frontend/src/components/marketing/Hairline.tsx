import { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

export function Hairline({ className, ...rest }: HTMLAttributes<HTMLHRElement>) {
  return <hr className={cn('border-0 border-t border-hairline', className)} {...rest} />
}
