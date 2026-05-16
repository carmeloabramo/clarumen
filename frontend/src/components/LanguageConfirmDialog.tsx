import { useTranslation } from 'react-i18next'
import {
  ResponsiveDialog,
  ResponsiveDialogContent,
  ResponsiveDialogDescription,
  ResponsiveDialogFooter,
  ResponsiveDialogHeader,
  ResponsiveDialogTitle,
} from '@/components/ui/responsive-dialog'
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
    <ResponsiveDialog open={open} onOpenChange={onOpenChange}>
      <ResponsiveDialogContent className="max-w-md">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{t('jobs.languageConfirm.title')}</ResponsiveDialogTitle>
          <ResponsiveDialogDescription>
            {t('jobs.languageConfirm.body', { detected: detectedLabel, default: defaultLabel })}
          </ResponsiveDialogDescription>
        </ResponsiveDialogHeader>
        <ResponsiveDialogFooter className="gap-2 sm:gap-2">
          <Button
            variant="outline"
            onClick={() => { onOpenChange(false); onPick(defaultLanguage) }}
          >
            {t('jobs.languageConfirm.useDefault', { language: defaultLabel })}
          </Button>
          <Button onClick={() => { onOpenChange(false); onPick(detectedLanguage) }}>
            {t('jobs.languageConfirm.useDetected', { language: detectedLabel })}
          </Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  )
}
