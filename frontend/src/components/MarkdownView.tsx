import ReactMarkdown from 'react-markdown'
import { UNTRUSTED_MARKDOWN_DISALLOWED } from '@/lib/safeUrl'
import { cn } from '@/lib/utils'

type Props = {
  value: string
  className?: string
}

export default function MarkdownView({ value, className }: Props) {
  return (
    <div className={cn('prose prose-sm dark:prose-invert max-w-none', className)}>
      <ReactMarkdown disallowedElements={[...UNTRUSTED_MARKDOWN_DISALLOWED]}>{value}</ReactMarkdown>
    </div>
  )
}
