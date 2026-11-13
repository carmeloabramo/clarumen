import ReactMarkdown from 'react-markdown'
import { UNTRUSTED_MARKDOWN_DISALLOWED } from '@/lib/safeUrl'
import { cn } from '@/lib/utils'

type Props = {
  value: string
  className?: string
}

/**
 * Renders CV Markdown as a styled "paper" sheet — a clean, recruiter-style CV
 * look for read/view mode. Storage stays Markdown (this is display only), so
 * tailoring is unaffected. Typography lives under the `.cv-preview` scope in
 * index.css and mirrors the executive_bold PDF template
 * (backend/app/templates/cv/executive_bold.css) — the product default — so
 * the on-screen view approximates the eventual export.
 *
 * Intentionally always a light "paper" sheet (even in dark mode) — a real CV is
 * on white — so we deliberately do NOT apply prose-invert here.
 */
export default function CvPreview({ value, className }: Props) {
  return (
    <div
      className={cn(
        'cv-preview mx-auto w-full max-w-[820px] rounded-md bg-white text-zinc-900 px-8 py-10 shadow-sm ring-1 ring-black/5 sm:px-10',
        className,
      )}
    >
      <ReactMarkdown disallowedElements={[...UNTRUSTED_MARKDOWN_DISALLOWED]}>{value}</ReactMarkdown>
    </div>
  )
}
