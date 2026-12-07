import { useEffect, useRef, useState } from 'react'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import Placeholder from '@tiptap/extension-placeholder'
import Link from '@tiptap/extension-link'
import { Markdown } from 'tiptap-markdown'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { Bold, Heading as HeadingIcon, Italic, Link as LinkIcon, List } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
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
 *
 * Reset-on-prop-change uses an internal "did the last change come from inside
 * the editor?" flag instead of a raw string compare. tiptap-markdown normalises
 * whitespace on output (trailing newlines, blank-line collapse), so a naive
 * `current !== value` check would misfire every render when the parent
 * reflects our own onChange output back as the value prop. The flag is set
 * on onUpdate (controlled flow) and on save (committed flow); the effect
 * consumes the flag and skips the reset when the prop change is our echo.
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
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [linkOpen, setLinkOpen] = useState(false)
  const [linkUrl, setLinkUrl] = useState('')

  // Tracks whether the most-recent change to the document came from inside
  // the editor (onUpdate or save). The reset effect consumes the flag and
  // skips the setContent — preserving cursor position and avoiding the
  // normalisation-loop bug.
  const fromInternalRef = useRef(false)

  const editor = useEditor({
    extensions: [
      // TipTap v3's StarterKit bundles Link; turn that copy off so the
      // configured one below (openOnClick: false) is the only one.
      StarterKit.configure({ link: false }),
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
      fromInternalRef.current = true
      const md = editor.storage.markdown.getMarkdown() as string
      if (props.onChange) {
        props.onChange(md)
        return
      }
      setDirty(true)
    },
    editorProps: {
      attributes: {
        // Tailwind's `dark:` variant applies based on the `.dark` ancestor at
        // render time, not on whether this className was conditionally added —
        // so a static class string is correct here and updates when the user
        // toggles theme. (Previous version read resolvedTheme inside this
        // closure, which was stale after mount.)
        class: 'prose prose-sm dark:prose-invert max-w-none focus:outline-none px-4 py-3 overflow-y-auto',
        style: `min-height: ${minHeight}; max-height: 70vh;`,
      },
    },
  })

  // External prop change → reset editor content. Skipped when fromInternalRef
  // is set, meaning the new value is just the parent reflecting our own
  // onChange output back. See class docstring for the normalisation-loop
  // rationale.
  useEffect(() => {
    if (!editor) return
    if (fromInternalRef.current) {
      fromInternalRef.current = false
      return
    }
    editor.commands.setContent(value, { emitUpdate: false })
    setDirty(false)
  }, [value, editor])

  const save = async () => {
    if (!editor || !dirty || !props.onSave) return
    setSaving(true)
    try {
      const md = editor.storage.markdown.getMarkdown() as string
      // Mark this change as internal so the parent's value reflection doesn't
      // trigger a wasted setContent + cursor jump.
      fromInternalRef.current = true
      await props.onSave(md)
      setDirty(false)
      toast.success(t('common.saved'))
    } finally {
      setSaving(false)
    }
  }

  const openLinkDialog = () => {
    if (!editor) return
    const prev = (editor.getAttributes('link').href as string | undefined) ?? ''
    setLinkUrl(prev)
    setLinkOpen(true)
  }

  const applyLink = () => {
    if (!editor) return
    const url = linkUrl.trim()
    if (url === '') {
      editor.chain().focus().unsetLink().run()
    } else {
      editor.chain().focus().extendMarkRange('link').setLink({ href: url }).run()
    }
    setLinkOpen(false)
  }

  if (!editor) return null

  return (
    <div className={cn('rounded-md border border-hairline bg-card overflow-hidden', className)}>
      <div className="flex items-center gap-0.5 border-b border-hairline bg-surface-1 px-2 py-1.5">
        {label && (
          <span className="eyebrow mr-2 pl-1">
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
          onClick={openLinkDialog}
          ariaLabel={t('components.tiptapField.toolbar.link')}
        >
          <LinkIcon className="h-3.5 w-3.5" />
        </ToolbarButton>
        {props.onSave && dirty && (
          <span className="ml-auto text-xs text-attention pr-1">
            {t('common.unsavedChanges')}
          </span>
        )}
      </div>
      <EditorContent editor={editor} />
      {props.onSave && (
        <div className="border-t border-hairline bg-surface-1 px-3 py-2 flex justify-end">
          <Button size="sm" onClick={save} disabled={!dirty || saving}>
            {saving ? t('common.saving') : t('common.save')}
          </Button>
        </div>
      )}

      <Dialog open={linkOpen} onOpenChange={setLinkOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{t('components.tiptapField.toolbar.link')}</DialogTitle>
            <DialogDescription>
              {t('components.tiptapField.toolbar.linkPrompt')}
            </DialogDescription>
          </DialogHeader>
          <Input
            value={linkUrl}
            onChange={(e) => setLinkUrl(e.target.value)}
            placeholder="https://"
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                applyLink()
              }
            }}
            autoFocus
          />
          <DialogFooter>
            <Button variant="ghost" onClick={() => setLinkOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button onClick={applyLink}>
              {t('common.save')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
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
