import { useState } from 'react'
import { Info, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { motion, AnimatePresence } from 'framer-motion'
import { isFlagSet, setLocalFlag } from '@/lib/localFlags'

const STORAGE_KEY = 'clarumen_preview_banner_dismissed_at'

type Props = {
  onReportBug: () => void
}

export default function PreviewBanner({ onReportBug }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(() => !isFlagSet(STORAGE_KEY))

  const dismiss = () => {
    setLocalFlag(STORAGE_KEY)
    setOpen(false)
  }

  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.div
          key="preview-banner"
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: 'auto', opacity: 1 }}
          exit={{ height: 0, opacity: 0 }}
          transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
          className="overflow-hidden border-b border-primary/20 bg-primary/5"
        >
          <div className="mx-auto max-w-6xl px-4 md:px-6 h-9 flex items-center justify-between gap-3 text-xs md:text-sm text-foreground/80">
            <div className="flex items-center gap-2 min-w-0">
              <Info className="h-3.5 w-3.5 shrink-0 text-primary" />
              <span className="truncate">{t('layout.previewBanner.message')}</span>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              <button
                type="button"
                onClick={onReportBug}
                className="underline underline-offset-2 hover:opacity-80"
              >
                {t('layout.previewBanner.reportBug')}
              </button>
              <button
                type="button"
                onClick={dismiss}
                aria-label={t('common.close')}
                className="text-muted-foreground hover:text-foreground"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
