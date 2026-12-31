import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertCircle, FileX, Loader2, Pin, ReceiptText, RotateCcw, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, type ListResult } from '../api'
import { ask } from '../lib/ask'
import { watchEmpty } from '../lib/emptyNotes'
import { useSearchHits } from '../lib/hits'
import { useNav } from '../lib/nav'
import { parseReceipt, RECEIPT_TEMPLATE } from '../lib/receipt'
import { forgetItem, rememberItem } from '../lib/recent'
import { showError } from '../lib/showError'
import { useModules } from '../modules'
import { driveFileUrl } from '../lib/driveLinks'
import { openInside } from '../lib/openLink'
import { useDriveMenu } from './drive/useDriveMenu'
import { EmptyState } from './EmptyState'
import History from './History'
import ActionItems from './item/ActionItems'
import { AutoTags } from './item/AutoTags'
import Details, { Suggested } from './item/Details'
import HitBar from './item/HitBar'
import { isMedia } from './item/media'
import Meta from './item/Meta'
import MoreMenu from './item/MoreMenu'
import { menuFor } from './item/menu'
import { usePictureMenu } from './item/usePictureMenu'
import { useItemActions } from './item/useItemActions'
import NoteBody from './item/NoteBody'
import { BackButton, Banner, ToolButton } from './item/parts'
import { Backlinks, MentionedIn, WrittenBefore } from './item/Related'
import { DriveBody, EmailBody } from './item/Sources'
import Summary from './item/Summary'
import ThingsToDo from './item/ThingsToDo'
import { NoteIcon, TitleInput } from './item/Title'
import { useSaving } from './item/useSaving'
import Loading from './Loading'
import NotebookSelect from './NotebookSelect'
import { OpenPage } from './PageSheet'
import ReceiptView from './ReceiptView'
import { ItemReminders } from './Reminders'
import { CloseButton } from './SheetHeader'
import TagInput from './TagInput'

/** `onDone` is given in focus mode, to step back out to the list, and `onClose` when it's open over another page. */
export default function ItemView({ id, onDone, onClose }: { id: string; onDone?: () => void; onClose?: () => void }) {
  const qc = useQueryClient()
  const nav = useNav()
  const navigate = useNavigate()
  const location = useLocation()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const { itemLayouts, modules } = useModules()
  const [historyOpen, setHistoryOpen] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  // The search that led here, with any typo corrections, so the matching words can be highlighted.
  const corrected = qc.getQueryData<ListResult>(['items', nav.listParams])?.corrected
  const searchText = onClose ? '' : [nav.q, corrected].filter(Boolean).join(' ')
  const query = useQuery({
    queryKey: ['item', id],
    queryFn: () => api.get(id),
    refetchInterval: (q) => (q.state.data?.status === 'processing' ? 1000 : false),
  })
  const opened = query.data
  const { save, saveBody, refresh, editorVersion, remountEditor } = useSaving(id, !!opened && !query.isPlaceholderData)
  // A module's own view of this kind of note, such as a recipe.
  const layout = itemLayouts.find((l) => opened?.tags.includes(l.tag))
  const laidOut = useMemo(
    () => (layout && opened?.body_html != null && !opened.trashed_at ? layout.parse(opened.body_html) : null),
    [layout, opened?.trashed_at, opened?.body_html],
  )
  const receipt = useMemo(
    () => (opened?.tags.includes('receipt') && !opened.trashed_at ? parseReceipt(opened.body_html) : null),
    [opened?.tags, opened?.trashed_at, opened?.body_html],
  )
  // Whether a laid-out note or receipt opens in its own view is decided once, when the note loads. Otherwise a
  // new one would switch away from the editor as soon as its first ingredient or line was typed.
  const [editingLayout, setEditingLayout] = useState<boolean | null>(null)
  const [editingReceipt, setEditingReceipt] = useState<boolean | null>(null)
  const [iconOpen, setIconOpen] = useState(false)
  if (opened && editingLayout === null) setEditingLayout(!laidOut)
  // One just added is still being read, and opens as a receipt once it has been.
  const receiptToCome = opened?.status === 'processing' && opened.tags.includes('receipt') && !receipt
  if (opened && editingReceipt === null && !receiptToCome) setEditingReceipt(!receipt)
  const layoutView = !!laidOut && editingLayout === false
  const receiptView = !!receipt && editingReceipt === false
  const hits = useSearchHits(scroller, searchText, `${id}:${!!query.data}:${editorVersion}:${layoutView}:${receiptView}`)
  const gone = query.error instanceof ApiError && query.error.status === 404
  // Leaving a note with nothing in it deletes it, so New note followed by going elsewhere leaves no empty note.
  useEffect(() => watchEmpty(qc, id, [RECEIPT_TEMPLATE, ...itemLayouts]), [qc, id, itemLayouts])
  useEffect(() => {
    if (opened && !opened.trashed_at) rememberItem(opened)
    if (gone) forgetItem(id)
  }, [opened, gone, id])

  const openedDrive = opened?.drive
  const mayEdit = !!openedDrive?.can_edit
  // Indexed files are the person's own. The title above renames the file, and the item's own entry trashes it.
  const driveMenu = useDriveMenu(
    openedDrive && {
      ...openedDrive,
      is_folder: false,
      can: { edit: mayEdit, move: mayEdit, copy: mayEdit, share: mayEdit, rename: false, trash: false, add: false },
    },
    { copied: (made) => void openInside(driveFileUrl(made)) },
  )
  const pictures = usePictureMenu()
  const { action, trash, layOut, summarise, summarising, addTask } = useItemActions(id, refresh)

  // Going back through history keeps Android's back button and the list's scroll position in step.
  const back = () => (location.key !== 'default' ? navigate(-1) : nav.go({ item: null }, { replace: true }))

  if (!query.data)
    return (
      <div className="flex h-full flex-col">
        <div className={clsx('flex px-2 pb-1', !onClose && 'pt-[calc(0.25rem+env(safe-area-inset-top))]')}>
          {onClose ? <CloseButton onClick={onClose} className="mt-2 mr-2 ml-auto" /> : <BackButton onClick={back} />}
        </div>
        <div className="mx-auto w-full max-w-3xl px-6 pt-2 md:pt-10">
          {gone ? (
            <EmptyState icon={<FileX size={22} />} title="This item no longer exists" />
          ) : (
            <Loading query={query} what="this" rows={4} lines={3} />
          )}
        </div>
      </div>
    )

  const item = query.data
  const trashed = !!item.trashed_at
  const leave = onClose ?? (() => nav.go({ item: null }))
  const deleteForever = async () => {
    const sure = await ask({
      title: 'Delete for good?',
      body: 'It can’t be brought back after this.',
      action: 'Delete',
      danger: true,
    })
    if (!sure) return
    try {
      await api.deleteForever(id)
    } catch (e) {
      return showError(e)
    }
    leave()
    forgetItem(id)
    refresh()
  }
  const actions = menuFor(item, {
    ai: !!caps.data?.ai,
    laidOutByModule: !!layout,
    modules,
    action,
    trash,
    layOut,
    onSummarise: summarise,
    onAddTask: addTask,
    onIcon: () => setIconOpen(true),
    onHistory: () => setHistoryOpen(true),
    onTrashed: leave,
    driveActions: driveMenu.actions,
  })
  const openTag = (tag: string) => nav.go({ tag, item: null, notebook: null, view: 'all', q: '' })

  return (
    <div className="flex h-full flex-col">
      <div
        className={clsx(
          'flex items-center gap-1 border-b border-line px-2 pb-1 text-xs text-faint md:py-2',
          onClose ? 'md:pr-3 md:pl-5' : 'pt-[calc(0.25rem+env(safe-area-inset-top))] md:px-6',
        )}
      >
        {!onClose && <BackButton onClick={back} />}
        <div className="hidden items-center gap-1 md:flex">
          <Meta item={item} />
        </div>
        <div className="ml-auto flex items-center gap-0.5">
          {trashed ? (
            <>
              <ToolButton icon={<RotateCcw size={15} />} label="Restore" onClick={action(() => api.restore(id), 'Restored')} />
              <ToolButton icon={<Trash2 size={15} />} label="Delete forever" danger onClick={deleteForever} />
            </>
          ) : (
            <>
              {layout && laidOut && editingLayout && (
                <ToolButton icon={<layout.icon size={15} />} label={layout.doneLabel} onClick={() => setEditingLayout(false)} />
              )}
              {receipt && editingReceipt && (
                <ToolButton
                  icon={<ReceiptText size={15} />}
                  label="Done editing: show the receipt"
                  onClick={() => setEditingReceipt(false)}
                />
              )}
              <ToolButton
                icon={
                  <Pin
                    size={15}
                    className={clsx('transition duration-300 ease-spring', item.pinned && '-rotate-12 fill-accent text-accent')}
                  />
                }
                label={item.pinned ? 'Unpin' : 'Pin'}
                onClick={() => save({ pinned: !item.pinned })}
              />
              <MoreMenu actions={actions} />
              {onDone && (
                <button
                  onClick={onDone}
                  title="Done (Esc)"
                  className="press ml-1 hidden rounded-full bg-raised px-3.5 py-1 text-[0.8125rem] font-medium text-ink transition hover:bg-line md:block"
                >
                  Done
                </button>
              )}
            </>
          )}
          {onClose && (
            <>
              <OpenPage to={`/?item=${id}`} />
              <CloseButton onClick={onClose} className="mr-0 md:mr-0" />
            </>
          )}
        </div>
      </div>

      <div ref={scroller} className="flex-1 overflow-y-auto" {...pictures.handlers}>
        {layout && layoutView ? (
          <layout.View item={item} data={laidOut} onEdit={() => setEditingLayout(true)} />
        ) : receiptView ? (
          <ReceiptView key={item.id} item={item} receipt={receipt} onTitle={(title) => save({ title })} />
        ) : (
          <>
            {hits.count > 1 && <HitBar hits={hits} />}
            <div className="mx-auto max-w-3xl animate-enter px-4 pt-5 pb-[calc(4rem+env(safe-area-inset-bottom))] md:px-8 md:pt-8 md:pb-24">
              <div className="group/title relative flex items-start gap-2.5">
                <NoteIcon item={item} open={iconOpen} setOpen={setIconOpen} onPick={(icon) => save({ icon })} />
                <TitleInput item={item} onSave={(title) => save({ title })} />
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-faint md:hidden">
                <Meta item={item} />
              </div>

              <Details item={item}>
                <div className="flex flex-wrap items-center gap-2 pt-2">
                  <NotebookSelect value={item.notebook_id} onChange={(notebook_id) => save({ notebook_id: notebook_id ?? '' })} />
                  <TagInput value={item.tags} onChange={(tags) => save({ tags })} onOpen={openTag}>
                    <AutoTags item={item} onOpen={openTag} />
                  </TagInput>
                  {caps.data?.semantic && !trashed && <Suggested item={item} onNotebook={(notebook_id) => save({ notebook_id })} />}
                </div>
                {!trashed && !item.reminders?.length && <ItemReminders itemId={item.id} reminders={[]} />}
              </Details>
              {/* Reminders still to do stay in view: they ask for something. */}
              {!trashed && !!item.reminders?.length && <ItemReminders itemId={item.id} reminders={item.reminders} />}

              {trashed && (
                <Banner icon={<Trash2 size={15} />}>
                  <span className="flex-1">This note is in the trash.</span>
                  <button onClick={action(() => api.restore(id), 'Restored')} className="press font-medium text-accent">
                    Restore
                  </button>
                </Banner>
              )}
              {item.status === 'processing' && (
                <Banner icon={<Loader2 size={15} className="animate-spin" />}>
                  {item.source === 'meeting'
                    ? 'Writing up the meeting: who said what, and a summary. It will appear here, under anything you write.'
                    : item.files.some((f) => f.processed === false && isMedia(f))
                      ? 'Listening to the recording. The transcript will appear here.'
                      : 'Reading the text. It will appear here when it’s ready.'}
                </Banner>
              )}
              {item.status === 'failed' && (
                <Banner icon={<AlertCircle size={15} />} tone="error">
                  Couldn’t read this: {item.error}
                </Banner>
              )}
              {!trashed && <ThingsToDo key={item.id} item={item} />}
              {!trashed && item.source === 'meeting' && item.status !== 'processing' && <ActionItems key={item.id} item={item} />}
              {(item.summary || summarising) && (
                <Summary
                  text={item.summary}
                  writing={summarising}
                  onUpdate={caps.data?.ai ? summarise : undefined}
                  onRemove={trashed ? undefined : () => save({ summary: '' })}
                />
              )}

              {/* A note's toolbar keeps its space above the words, which is gap enough. */}
              <div className={item.email || item.drive ? 'mt-6' : 'mt-1'}>
                {item.email ? (
                  <EmailBody item={item} email={item.email} query={searchText} />
                ) : item.drive ? (
                  <DriveBody item={item} drive={item.drive} query={searchText} />
                ) : (
                  <NoteBody key={editorVersion} item={item} query={searchText} onChange={saveBody} />
                )}
              </div>
              {item.backlinks?.length > 0 && <Backlinks links={item.backlinks} />}
              {!trashed && <WrittenBefore item={item} />}
              {!trashed && <MentionedIn id={id} />}
            </div>
          </>
        )}
      </div>
      {pictures.menu}
      {driveMenu.sheets}
      {historyOpen && <History item={item} onClose={() => setHistoryOpen(false)} onRestored={remountEditor} />}
    </div>
  )
}
