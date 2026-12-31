import { useEditorState, type Editor } from '@tiptap/react'
import clsx from 'clsx'
import { Bold, Italic, Link as LinkIcon, List, ListOrdered, Quote, Underline } from 'lucide-react'
import { type ReactNode } from 'react'
import { askText } from '@/lib/ask'
import { keys } from '@/lib/keys'

export function Formatting({ editor }: { editor: Editor }) {
  const s = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive('bold'),
      italic: e.isActive('italic'),
      underline: e.isActive('underline'),
      link: e.isActive('link'),
      bullet: e.isActive('bulletList'),
      ordered: e.isActive('orderedList'),
      quote: e.isActive('blockquote'),
    }),
  })
  const c = () => editor.chain().focus()
  const link = async () => {
    if (s.link) return void c().extendMarkRange('link').unsetLink().run()
    const answer = (await askText({ title: 'Add a link', action: 'Add link', input: { placeholder: 'https://', type: 'text' } }))?.trim()
    if (!answer) return
    const href = /^[a-z]+:/i.test(answer) ? answer : `https://${answer}`
    // With nothing selected, the address itself is what's linked.
    if (editor.state.selection.empty)
      c()
        .insertContent([
          { type: 'text', text: answer, marks: [{ type: 'link', attrs: { href } }] },
          { type: 'text', text: ' ' },
        ])
        .run()
    else c().setLink({ href }).run()
  }
  return (
    <>
      <Tool label={keys('Bold (⌘B)')} on={s.bold} onClick={() => c().toggleBold().run()}>
        <Bold size={16} />
      </Tool>
      <Tool label={keys('Italic (⌘I)')} on={s.italic} onClick={() => c().toggleItalic().run()}>
        <Italic size={16} />
      </Tool>
      <Tool label={keys('Underline (⌘U)')} on={s.underline} onClick={() => c().toggleUnderline().run()}>
        <Underline size={16} />
      </Tool>
      <Tool label={s.link ? 'Remove link' : 'Link'} on={s.link} onClick={link}>
        <LinkIcon size={16} />
      </Tool>
      <Tool label="Bullet list" on={s.bullet} onClick={() => c().toggleBulletList().run()}>
        <List size={16} />
      </Tool>
      <Tool label="Numbered list" on={s.ordered} onClick={() => c().toggleOrderedList().run()}>
        <ListOrdered size={16} />
      </Tool>
      <Tool label="Quote" on={s.quote} onClick={() => c().toggleBlockquote().run()}>
        <Quote size={16} />
      </Tool>
    </>
  )
}

export function Tool({ label, on, onClick, children }: { label: string; on?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={on}
      // Keeps the text selected, and a phone's keyboard open.
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className={clsx(
        'press grid size-9 shrink-0 place-items-center rounded-full transition hover:bg-raised md:size-8',
        on ? 'bg-accent-soft text-accent' : 'text-muted hover:text-ink',
      )}
    >
      {children}
    </button>
  )
}
