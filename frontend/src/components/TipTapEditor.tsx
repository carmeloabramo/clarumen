import { useEditor, EditorContent } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { Markdown } from 'tiptap-markdown'
import { useEffect, useRef, useState } from 'react'

interface Props {
  initialValue: string
  onSave: (md: string) => Promise<void>
  resetKey?: number
}

export default function TipTapEditor({ initialValue, onSave, resetKey }: Props) {
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const savedTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const editor = useEditor(
    {
      extensions: [
        StarterKit,
        Markdown.configure({ html: false, transformPastedText: true }),
      ],
      content: initialValue,
      editorProps: {
        attributes: {
          class: 'prose prose-neutral prose-sm max-w-none focus:outline-none min-h-[500px] px-6 py-5',
        },
      },
    },
    [resetKey]
  )

  // Sync external content changes (e.g. after import) without triggering on editor-internal updates
  const lastExternal = useRef(initialValue)
  useEffect(() => {
    if (!editor || initialValue === lastExternal.current) return
    lastExternal.current = initialValue
    editor.commands.setContent(initialValue)
  }, [initialValue, editor])

  const handleSave = async () => {
    if (!editor) return
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const md = (editor.storage as any).markdown.getMarkdown() as string
    setSaving(true)
    setSaved(false)
    try {
      await onSave(md)
      setSaved(true)
      if (savedTimer.current) clearTimeout(savedTimer.current)
      savedTimer.current = setTimeout(() => setSaved(false), 2500)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="border border-neutral-200 rounded overflow-hidden">
      {/* Toolbar */}
      <div className="flex items-center gap-1 border-b border-neutral-200 bg-neutral-50 px-3 py-2">
        <ToolButton onClick={() => editor?.chain().focus().toggleBold().run()} label="B" title="Bold" className="font-bold" />
        <ToolButton onClick={() => editor?.chain().focus().toggleItalic().run()} label="I" title="Italic" className="italic" />
        <div className="w-px h-4 bg-neutral-300 mx-1" />
        <ToolButton onClick={() => editor?.chain().focus().toggleHeading({ level: 2 }).run()} label="H2" title="Heading 2" />
        <ToolButton onClick={() => editor?.chain().focus().toggleHeading({ level: 3 }).run()} label="H3" title="Heading 3" />
        <div className="w-px h-4 bg-neutral-300 mx-1" />
        <ToolButton onClick={() => editor?.chain().focus().toggleBulletList().run()} label="• List" title="Bullet list" />
        <ToolButton onClick={() => editor?.chain().focus().toggleOrderedList().run()} label="1. List" title="Numbered list" />
        <div className="w-px h-4 bg-neutral-300 mx-1" />
        <ToolButton onClick={() => editor?.chain().focus().setHorizontalRule().run()} label="—" title="Divider" />
        <div className="flex-1" />
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-3 py-1 text-sm bg-neutral-900 text-white rounded disabled:opacity-50 hover:bg-neutral-700 transition-colors"
        >
          {saving ? 'Saving…' : saved ? 'Saved' : 'Save'}
        </button>
      </div>

      {/* Editor */}
      <div className="bg-white">
        <EditorContent editor={editor} />
      </div>
    </div>
  )
}

function ToolButton({
  onClick,
  label,
  title,
  className = '',
}: {
  onClick: () => void
  label: string
  title: string
  className?: string
}) {
  return (
    <button
      onClick={onClick}
      title={title}
      className={`px-2 py-1 text-xs text-neutral-600 hover:bg-neutral-200 rounded ${className}`}
    >
      {label}
    </button>
  )
}
