import { useState } from 'react'
import { MessageCircle } from 'lucide-react'
import CoachChat from './CoachChat'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

type Props = {
  context: 'coach' | 'career_base'
  openingHint?: string
  placeholder?: string
}

export default function FloatingCoach({ context, openingHint, placeholder }: Props) {
  const [open, setOpen] = useState(false)

  return (
    <>
      <Button
        onClick={() => setOpen(true)}
        className="fixed bottom-6 right-6 rounded-full h-12 w-12 p-0 shadow-lg z-30"
        aria-label="Ask the coach"
      >
        <MessageCircle className="h-5 w-5" />
      </Button>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          side="right"
          className="flex flex-col p-0 w-full sm:max-w-md sm:w-[28rem]"
        >
          <SheetHeader className="px-4 py-3 border-b border-border">
            <SheetTitle>Coach</SheetTitle>
            <SheetDescription className="text-xs">
              Ask for help while you edit. Closes anytime — the conversation is kept.
            </SheetDescription>
          </SheetHeader>
          <div className="flex-1 min-h-0">
            <CoachChat
              context={context}
              openingHint={openingHint}
              placeholder={placeholder}
            />
          </div>
        </SheetContent>
      </Sheet>
    </>
  )
}
