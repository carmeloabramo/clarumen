import { MessageCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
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
  open: boolean
  onOpenChange: (open: boolean) => void
  openingHint?: string
  placeholder?: string
}

export default function FloatingCoach({ context, open, onOpenChange, openingHint, placeholder }: Props) {
  const { t } = useTranslation()

  return (
    <>
      <Button
        onClick={() => onOpenChange(true)}
        className="fixed bottom-6 right-6 rounded-full h-12 px-5 shadow-lg z-30 gap-2 whitespace-nowrap shrink-0"
        aria-label={t('floatingCoach.openAria')}
      >
        <MessageCircle className="h-5 w-5" />
        <span aria-hidden="true">{t('floatingCoach.buttonLabel')}</span>
      </Button>

      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent
          side="right"
          className="flex flex-col p-0 w-full sm:max-w-md sm:w-[28rem]"
        >
          <SheetHeader className="px-4 py-3 border-b border-border">
            <SheetTitle>{t('floatingCoach.title')}</SheetTitle>
            <SheetDescription className="text-xs">
              {t('floatingCoach.subtitle')}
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
