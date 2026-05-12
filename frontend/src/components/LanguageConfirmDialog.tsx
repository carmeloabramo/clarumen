import { useTranslation } from 'react-i18next'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { LANGUAGE_LABELS } from '../i18n/languages'

type Props = {
  open: boolean
  onOpenChange: (open: boolean) => void
  detectedLanguage: string // e.g. 'de'
  defaultLanguage: string // user's cv_language, e.g. 'en'
  onPick: (target: string) => void
}

/**
 * Asks the user whether to generate a job artefact (tailored CV / cover letter)
 * in the JD's detected language or in their default cv_language. Fires onPick
 * with the chosen ISO code; the caller passes that to the API as target_language.
 */
export default function LanguageConfirmDialog({
  open,
  onOpenChange,
  detectedLanguage,
  defaultLanguage,
  onPick,
}: Props) {
  const { t } = useTranslation()
  const detectedLabel = LANGUAGE_LABELS[detectedLanguage] ?? detectedLanguage
  const defaultLabel = LANGUAGE_LABELS[defaultLanguage] ?? defaultLanguage

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{t('jobs.languageConfirm.title')}</DialogTitle>
          <DialogDescription>
            {t('jobs.languageConfirm.body', { detected: detectedLabel, default: defaultLabel })}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter className="gap-2 sm:gap-2">
          <Button
            variant="outline"
            onClick={() => { onOpenChange(false); onPick(defaultLanguage) }}
          >
            {t('jobs.languageConfirm.useDefault', { language: defaultLabel })}
          </Button>
          <Button onClick={() => { onOpenChange(false); onPick(detectedLanguage) }}>
            {t('jobs.languageConfirm.useDetected', { language: detectedLabel })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
