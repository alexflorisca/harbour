import { OpenAbout } from '../components/AboutSheet'
import { OpenContact } from '../components/ContactOverlay'
import { OpenDriveFile } from '../components/drive/FileOverlay'
import { OpenNote } from '../components/NoteSheet'
import { OpenTask } from '../components/tasks/OpenTask'
import type { OverKind } from '../lib/over'
import { useModules } from '../modules'

const CORE: Record<string, OverKind> = {
  note: { View: OpenNote, page: (id) => `/?item=${id}` },
  about: { View: OpenAbout, page: (id) => `/about/${id}` },
  task: { View: OpenTask },
  contact: { View: OpenContact },
  file: { View: OpenDriveFile },
}

/** Every kind of thing that opens over a page, with those of the modules that are on. */
export function useOverKinds(): Record<string, OverKind> {
  const { modules } = useModules()
  return Object.assign({}, CORE, ...modules.map((m) => m.over))
}
