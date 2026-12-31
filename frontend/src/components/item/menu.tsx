import { Download, History as HistoryIcon, ListChecks, Mail, ReceiptText, RefreshCw, SmilePlus, Sparkles, Trash2 } from 'lucide-react'
import { api, type Item } from '../../api'
import { openLink } from '../../lib/openLink'
import { saveFile } from '../../lib/saveFile'
import type { useModules } from '../../modules'
import { isMedia, readable } from './media'
import type { MenuAction } from './MoreMenu'
import type { ItemActions } from './useItemActions'

interface Options extends Pick<ItemActions, 'action' | 'trash' | 'layOut'> {
  ai: boolean
  /** A module has its own view of this kind of note, such as a recipe. */
  laidOutByModule: boolean
  modules: ReturnType<typeof useModules>['modules']
  onSummarise: () => void
  onAddTask: (item: Item) => void
  onIcon: () => void
  onHistory: () => void
  onTrashed: () => void
  /** What can be done to it in Google Drive, for a file from there. */
  driveActions: MenuAction[]
}

/** What the open item's More menu offers, which depends on the kind of item it is. */
export function menuFor(
  item: Item,
  { ai, laidOutByModule, modules, action, trash, layOut, onSummarise, onAddTask, onIcon, onHistory, onTrashed, driveActions }: Options,
): MenuAction[] {
  const pdfs = item.files.filter((f) => f.role === 'original' && f.mime === 'application/pdf')
  // A receipt is already laid out and filed, and its own view shows no summary or icon.
  const receipt = item.tags.includes('receipt')
  return [
    ai &&
      !receipt && {
        icon: <Sparkles size={15} />,
        label: item.summary ? 'Update the summary' : 'Summarise',
        onClick: onSummarise,
      },
    ai &&
      !receipt && {
        icon: <Sparkles size={15} />,
        label: 'Auto-organise',
        onClick: action(() => api.organise(item.id), 'Organising…'),
      },
    item.email && {
      icon: <ListChecks size={15} />,
      label: 'Add as a task',
      onClick: () => onAddTask(item),
    },
    !receipt &&
      !laidOutByModule &&
      (item.files.some((f) => f.role === 'original' && !isMedia(f)) || !!item.email) && {
        icon: <ReceiptText size={15} />,
        label: 'Lay out as a receipt',
        onClick: () => layOut(api.makeReceipt(item.id), 'Reading the receipt…', 'Laid out as a receipt'),
      },
    ...modules.flatMap((m) => m.itemActions?.(item, { layOut }) ?? []),
    item.email && {
      icon: <Mail size={15} />,
      label: 'View email',
      onClick: () => openLink(item.email!.link),
    },
    ...pdfs.map((f) => ({
      icon: <Download size={15} />,
      label: pdfs.length === 1 ? 'Save PDF' : `Save ${f.filename}`,
      onClick: () => saveFile(readable(item, f).url),
    })),
    ...driveActions,
    ((item.files.length > 0 && !laidOutByModule) || (item.drive && item.drive.text_state !== 'none')) && {
      icon: <RefreshCw size={15} />,
      label: 'Read the file again',
      onClick: action(() => api.reprocess(item.id), 'Reading it again…'),
    },
    !receipt && {
      icon: <SmilePlus size={15} />,
      label: item.icon ? 'Change the icon' : 'Add an icon',
      onClick: onIcon,
    },
    item.kind === 'note' && {
      icon: <HistoryIcon size={15} />,
      label: 'Version history',
      onClick: onHistory,
    },
    {
      icon: <Trash2 size={15} />,
      label: 'Move to trash',
      onClick: async () => {
        if (await trash(item)) onTrashed()
      },
    },
  ]
}
