import { useEffect, useState } from 'react'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import Placeholder from '@tiptap/extension-placeholder'
import Link from '@tiptap/extension-link'
import { Markdown } from 'tiptap-markdown'
import { useTheme } from 'next-themes'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Bold, Heading as HeadingIcon, Italic, Link as LinkIcon, List } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

// tiptap-markdown extends the editor's storage at runtime but ships no
// type augmentation. Declare it here so editor.storage.markdown.getMarkdown()
// is type-safe — kept local to this file since it's the only consumer.
declare module '@tiptap/core' {
  interface Storage {
    markdown: { getMarkdown: () => string }
  }
}

/**
 * TipTapField — rendered-doc markdown editor.
 *
 * Drop-in replacement for MarkdownField in Coach synthesis ({ value, onSave }
 * pattern) and a controlled-style editor for TailoringView ({ value, onChange }
 * pattern). Exactly one of `onSave` / `onChange` must be provided.
 *
 * - onSave: internal Save button is rendered; field tracks dirty/saving state
 *   and the parent's onSave runs on click. Matches MarkdownField's two-stage
 *   "commit draft up to parent state" pattern used by CareerCoach synthesis.
 * - onChange: no internal Save UI; fires per-keystroke with the current
 *   markdown. Matches TailoringView's controlled-state pattern (parent's
 *   own toolbar buttons handle persistence).
 *
 * Markdown roundtrip via `tiptap-markdown` — markdown is the wire format;
 * editor.storage.markdown.getMarkdown() pulls it back on every onUpdate.
 */

type SharedProps = {
  value: string
  label?: string
  placeholder?: string
  minHeight?: string
  className?: string
}

type SaveProps = SharedProps & {
  onSave: (next: string) => Promise<void> | void
  onChange?: undefined
}

type ChangeProps = SharedProps & {
  onChange: (next: string) => void
  onSave?: undefined
}

type Props = SaveProps | ChangeProps

export default function TipTapField(props: Props) {
  const { value, label, placeholder, minHeight = '240px', className } = props
  const { t } = useTranslation()
  const { resolvedTheme } = useTheme()
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        // tiptap-markdown handles heading parsing; starter-kit's headings stay.
        // Disable code-block highlighting — not needed for prose CV / strategy content.
      }),
      Placeholder.configure({ placeholder: placeholder ?? '' }),
      Link.configure({ openOnClick: false, autolink: true }),
      Markdown.configure({
        html: false,
        tightLists: true,
        linkify: false,
        breaks: false,
        transformPastedText: true,
      }),
    ],
    content: value,
    onUpdate: ({ editor }) => {
      const md = editor.storage.markdown.getMarkdown() as string
      if (props.onChange) {
        props.onChange(md)
        return
      }
      setDirty(true)
    },
    editorProps: {
      attributes: {
        // Tailwind prose for typographic rhythm; theme-aware via next-themes.
        // overflow-y: auto so long documents scroll inside the editor surface.
        class: cn(
          'prose prose-sm max-w-none focus:outline-none px-4 py-3 overflow-y-auto',
          resolvedTheme === 'dark' && 'dark:prose-invert',
        ),
        style: `min-height: ${minHeight}; max-height: 70vh;`,
      },
    },
  })

  // Reset editor content when prop value changes from outside (e.g. parent
  // re-fetches). Matches MarkdownField's `useEffect([value])` behaviour.
  // Guard against the editor being null during teardown.
  useEffect(() => {
    if (!editor) return
    const current = editor.storage.markdown.getMarkdown() as string
    if (current !== value) {
      editor.commands.setContent(value, { emitUpdate: false })
      setDirty(false)
    }
  }, [value, editor])

  const save = async () => {
    if (!editor || !dirty || !props.onSave) return
    setSaving(true)
    try {
      const md = editor.storage.markdown.getMarkdown() as string
      await props.onSave(md)
      setDirty(false)
      toast.success(t('common.saved'))
    } finally {
      setSaving(false)
    }
  }

  const promptLink = () => {
    if (!editor) return
    const prev = editor.getAttributes('link').href as string | undefined
    const url = window.prompt(t('components.tiptapField.toolbar.linkPrompt'), prev ?? '')
    if (url === null) return
    if (url === '') {
      editor.chain().focus().unsetLink().run()
      return
    }
    editor.chain().focus().extendMarkRange('link').setLink({ href: url }).run()
  }

  if (!editor) return null

  return (
    <div className={cn('rounded-md border border-hairline bg-card overflow-hidden', className)}>
      <div className="flex items-center gap-0.5 border-b border-hairline bg-surface-1 px-2 py-1.5">
        {label && (
          <span className="text-[11px] uppercase tracking-[0.06em] font-medium text-muted-foreground mr-2 pl-1">
            {label}
          </span>
        )}
        <ToolbarButton
          active={editor.isActive('heading', { level: 2 })}
          onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
          ariaLabel={t('components.tiptapField.toolbar.heading')}
        >
          <HeadingIcon className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          active={editor.isActive('bold')}
          onClick={() => editor.chain().focus().toggleBold().run()}
          ariaLabel={t('components.tiptapField.toolbar.bold')}
        >
          <Bold className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          active={editor.isActive('italic')}
          onClick={() => editor.chain().focus().toggleItalic().run()}
          ariaLabel={t('components.tiptapField.toolbar.italic')}
        >
          <Italic className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          active={editor.isActive('bulletList')}
          onClick={() => editor.chain().focus().toggleBulletList().run()}
          ariaLabel={t('components.tiptapField.toolbar.bulletList')}
        >
          <List className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton
          active={editor.isActive('link')}
          onClick={promptLink}
          ariaLabel={t('components.tiptapField.toolbar.link')}
        >
          <LinkIcon className="h-3.5 w-3.5" />
        </ToolbarButton>
        {props.onSave && dirty && (
          <span className="ml-auto text-xs text-attention pr-1">
            {t('components.markdownField.unsavedChanges')}
          </span>
        )}
      </div>
      <EditorContent editor={editor} />
      {props.onSave && (
        <div className="border-t border-hairline bg-surface-1 px-3 py-2 flex justify-end">
          <Button size="sm" onClick={save} disabled={!dirty || saving}>
            {saving ? t('components.markdownField.saving') : t('components.markdownField.save')}
          </Button>
        </div>
      )}
    </div>
  )
}

function ToolbarButton({
  active,
  onClick,
  ariaLabel,
  children,
}: {
  active: boolean
  onClick: () => void
  ariaLabel: string
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={ariaLabel}
      title={ariaLabel}
      className={cn(
        'inline-flex items-center justify-center h-7 w-7 rounded-sm transition-colors',
        'hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 ring-offset-background',
        active ? 'bg-accent text-accent-foreground' : 'text-muted-foreground',
      )}
    >
      {children}
    </button>
  )
}
