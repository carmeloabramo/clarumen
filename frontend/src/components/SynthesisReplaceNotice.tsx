import { useTranslation } from 'react-i18next'
import { AlertTriangle } from 'lucide-react'

type Props = {
  sectionLabel: string
  currentMd: string
}

/**
 * Shown above a synthesis-review editor when the target library doc already
 * holds content that Save will overwrite. Warns, and offers a read-only
 * "View current" disclosure so the user can copy/merge the existing content
 * into the editable draft before saving.
 *
 * Renders nothing when there is nothing to replace. Uses a native <details>
 * — keyboard-operable with no focus-trap burden.
 */
export default function SynthesisReplaceNotice({ sectionLabel, currentMd }: Props) {
  const { t } = useTranslation()
  if (!currentMd.trim()) return null
  return (
    <div className="mb-2 text-xs">
      <p className="flex items-center gap-1.5 text-attention">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden />
        {t('careerCoach.synthesis.replacesCurrent', { section: sectionLabel })}
      </p>
      <details className="mt-1">
        <summary className="cursor-pointer select-none text-muted-foreground hover:text-foreground">
          {t('careerCoach.synthesis.viewCurrent')}
        </summary>
        <div className="mt-1.5 max-h-48 overflow-y-auto whitespace-pre-wrap rounded-md border border-hairline bg-muted/40 p-3 text-muted-foreground">
          {currentMd}
        </div>
      </details>
    </div>
  )
}
