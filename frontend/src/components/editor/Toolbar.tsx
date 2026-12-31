import { useEditorState, type Editor } from '@tiptap/react'
import clsx from 'clsx'
import {
  BetweenHorizontalEnd,
  BetweenVerticalEnd,
  Brackets,
  Bold,
  Code2,
  Columns2,
  Heading1,
  Heading2,
  Italic,
  Link as LinkIcon,
  List,
  ListChecks,
  ListOrdered,
  Quote,
  Rows2,
  Strikethrough,
  Table,
  Trash2,
} from 'lucide-react'
import { TextSelection, type Transaction } from '@tiptap/pm/state'
import { useEffect, useRef, type ReactNode } from 'react'
import { askText } from '../../lib/ask'
import { keys } from '../../lib/keys'

export function Toolbar({ editor }: { editor: Editor }) {
  const s = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      bold: e.isActive('bold'),
      italic: e.isActive('italic'),
      strike: e.isActive('strike'),
      h1: e.isActive('heading', { level: 1 }),
      h2: e.isActive('heading', { level: 2 }),
      bullet: e.isActive('bulletList'),
      ordered: e.isActive('orderedList'),
      task: e.isActive('taskList'),
      quote: e.isActive('blockquote'),
      code: e.isActive('codeBlock'),
      link: e.isActive('link'),
      table: e.isActive('table'),
      focused: e.isFocused,
    }),
  })
  const c = () => editor.chain().focus()
  // On a phone the bar scrolls sideways, so the table buttons would appear out of sight at its end.
  const tableTools = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (s.table) tableTools.current?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' })
  }, [s.table])
  return (
    // Shown only while writing, so a note being read is just its words. It keeps its place, so text never jumps.
    <div
      className={clsx(
        'sticky top-0 z-10 -mx-2 mb-1 flex items-center gap-0.5 overflow-x-auto rounded-xl bg-raised/80 p-1 backdrop-blur-md transition-opacity duration-500 [scrollbar-width:none] md:flex-wrap',
        !s.focused && 'pointer-events-none opacity-0',
      )}
    >
      <Btn active={s.h1} label="Heading 1" onClick={() => c().toggleHeading({ level: 1 }).run()}>
        <Heading1 size={16} />
      </Btn>
      <Btn active={s.h2} label="Heading 2" onClick={() => c().toggleHeading({ level: 2 }).run()}>
        <Heading2 size={16} />
      </Btn>
      <Sep />
      <Btn active={s.bold} label={keys('Bold (⌘B)')} onClick={() => c().toggleBold().run()}>
        <Bold size={15} />
      </Btn>
      <Btn active={s.italic} label={keys('Italic (⌘I)')} onClick={() => c().toggleItalic().run()}>
        <Italic size={15} />
      </Btn>
      <Btn active={s.strike} label="Strikethrough" onClick={() => c().toggleStrike().run()}>
        <Strikethrough size={15} />
      </Btn>
      <Btn
        active={s.link}
        label="Link"
        onClick={async () => {
          if (s.link) return c().unsetLink().run()
          const url = await askText({ title: 'Add a link', action: 'Add link', input: { placeholder: 'https://', type: 'url' } })
          if (url)
            c()
              .setLink({ href: /^[a-z]+:/i.test(url) ? url : `https://${url}` })
              .run()
        }}
      >
        <LinkIcon size={15} />
      </Btn>
      <Btn active={false} label="Link to a note, file or email ([[)" onClick={() => c().insertContent({ type: 'text', text: '[[' }).run()}>
        <Brackets size={15} />
      </Btn>
      <Sep />
      <Btn active={s.bullet} label="Bullet list" onClick={() => c().toggleBulletList().run()}>
        <List size={16} />
      </Btn>
      <Btn active={s.ordered} label="Numbered list" onClick={() => c().toggleOrderedList().run()}>
        <ListOrdered size={16} />
      </Btn>
      <Btn active={s.task} label="Checklist" onClick={() => c().toggleTaskList().run()}>
        <ListChecks size={16} />
      </Btn>
      <Sep />
      <Btn active={s.quote} label="Quote" onClick={() => c().toggleBlockquote().run()}>
        <Quote size={15} />
      </Btn>
      <Btn active={s.code} label="Code block" onClick={() => c().toggleCodeBlock().run()}>
        <Code2 size={15} />
      </Btn>
      <Btn
        active={s.table}
        label="Table"
        onClick={() => (s.table ? c().run() : c().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run())}
      >
        <Table size={15} />
      </Btn>
      {/* Row and column changes appear only with the cursor in a table, so the bar stays short the rest of the time. */}
      {s.table && (
        <span ref={tableTools} className="flex shrink-0 items-center gap-0.5">
          <Sep />
          <Btn active={false} label="Add a row below" onClick={() => c().addRowAfter().command(intoNextRow).run()}>
            <BetweenHorizontalEnd size={15} />
          </Btn>
          <Btn active={false} label="Add a column to the right" onClick={() => c().addColumnAfter().run()}>
            <BetweenVerticalEnd size={15} />
          </Btn>
          <Btn active={false} label="Delete this row" onClick={() => c().deleteRow().run()}>
            <Rows2 size={15} />
          </Btn>
          <Btn active={false} label="Delete this column" onClick={() => c().deleteColumn().run()}>
            <Columns2 size={15} />
          </Btn>
          <Btn active={false} label="Delete the table" onClick={() => c().deleteTable().run()}>
            <Trash2 size={15} />
          </Btn>
        </span>
      )}
    </div>
  )
}

/** Moves the cursor to the start of the row below, so a row just added can be typed into straight away. */
function intoNextRow({ tr }: { tr: Transaction }) {
  const { $from } = tr.selection
  for (let d = $from.depth; d > 0; d--) {
    if ($from.node(d).type.name !== 'tableRow') continue
    const next = $from.after(d)
    if (next >= tr.doc.content.size) return true
    tr.setSelection(TextSelection.near(tr.doc.resolve(next + 1)))
    return true
  }
  return true
}

function Btn({ active, label, onClick, children }: { active: boolean; label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className={clsx(
        'shrink-0 rounded-lg p-2.5 transition md:p-1.5',
        active ? 'bg-panel text-accent shadow-card' : 'text-muted hover:bg-panel/70 hover:text-ink',
      )}
    >
      {children}
    </button>
  )
}

function Sep() {
  return <span className="mx-1 h-5 w-px shrink-0 bg-line" />
}
