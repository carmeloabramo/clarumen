import ReactMarkdown from 'react-markdown'

type Props = {
  value: string
  className?: string
}

export default function MarkdownView({ value, className }: Props) {
  return (
    <div className={`prose prose-sm dark:prose-invert max-w-none ${className ?? ''}`}>
      <ReactMarkdown>{value}</ReactMarkdown>
    </div>
  )
}
