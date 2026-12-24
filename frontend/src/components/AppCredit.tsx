import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'

/**
 * The author credit and source link. Required by the additional term in
 * NOTICE.md (AGPL-3.0 section 7(b)): keep it visible in modified versions.
 */
export const SOURCE_URL = 'https://github.com/carmeloabramo/clarumen'

export function AppCredit({ className }: { className?: string }) {
  const { t } = useTranslation()
  return (
    <p className={cn('text-xs', className)}>
      {t('credit.builtBy', { name: 'Carmelo Abramo' })} ·{' '}
      <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-foreground">
        {t('credit.sourceCode')}
      </a>
    </p>
  )
}
