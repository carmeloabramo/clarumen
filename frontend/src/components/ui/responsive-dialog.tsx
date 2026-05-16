import * as React from 'react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { useIsMobile } from '@/hooks/use-mobile'
import { cn } from '@/lib/utils'

// Switches between a centered Dialog on desktop and a bottom Sheet on mobile.
// Same children API as the underlying primitives — drop-in replacement for
// Dialog/DialogContent/Header/Title/Footer.

type RootProps = {
  open?: boolean
  onOpenChange?: (open: boolean) => void
  children: React.ReactNode
}

export function ResponsiveDialog({ open, onOpenChange, children }: RootProps) {
  const isMobile = useIsMobile()
  if (isMobile) {
    return (
      <Sheet open={open} onOpenChange={onOpenChange}>
        {children}
      </Sheet>
    )
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {children}
    </Dialog>
  )
}

type ContentProps = React.HTMLAttributes<HTMLDivElement> & {
  children: React.ReactNode
}

export function ResponsiveDialogContent({ className, children, ...props }: ContentProps) {
  const isMobile = useIsMobile()
  if (isMobile) {
    return (
      <SheetContent
        side="bottom"
        className={cn(
          'max-h-[92dvh] overflow-y-auto pb-[max(1.5rem,env(safe-area-inset-bottom))] rounded-t-lg',
          className,
        )}
        {...props}
      >
        {children}
      </SheetContent>
    )
  }
  return (
    <DialogContent className={className} {...props}>
      {children}
    </DialogContent>
  )
}

export function ResponsiveDialogHeader(props: React.HTMLAttributes<HTMLDivElement>) {
  const isMobile = useIsMobile()
  return isMobile ? <SheetHeader {...props} /> : <DialogHeader {...props} />
}

export function ResponsiveDialogFooter(props: React.HTMLAttributes<HTMLDivElement>) {
  const isMobile = useIsMobile()
  return isMobile ? <SheetFooter {...props} /> : <DialogFooter {...props} />
}

export const ResponsiveDialogTitle = React.forwardRef<
  HTMLHeadingElement,
  React.ComponentPropsWithoutRef<typeof DialogTitle>
>((props, ref) => {
  const isMobile = useIsMobile()
  return isMobile ? <SheetTitle ref={ref} {...props} /> : <DialogTitle ref={ref} {...props} />
})
ResponsiveDialogTitle.displayName = 'ResponsiveDialogTitle'

export const ResponsiveDialogDescription = React.forwardRef<
  HTMLParagraphElement,
  React.ComponentPropsWithoutRef<typeof DialogDescription>
>((props, ref) => {
  const isMobile = useIsMobile()
  return isMobile ? (
    <SheetDescription ref={ref} {...props} />
  ) : (
    <DialogDescription ref={ref} {...props} />
  )
})
ResponsiveDialogDescription.displayName = 'ResponsiveDialogDescription'
