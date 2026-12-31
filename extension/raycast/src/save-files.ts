import { getSelectedFinderItems, showHUD, showToast, Toast } from '@raycast/api'
import { openAsBlob } from 'node:fs'
import { stat } from 'node:fs/promises'
import { basename } from 'node:path'
import { api, Problem, say } from './lib/harbour'
import { plural } from './lib/words'

export default async function SaveFiles() {
  try {
    const selected = await getSelectedFinderItems().catch(() => [])
    const files: string[] = []
    for (const { path } of selected) if ((await stat(path)).isFile()) files.push(path)
    if (!files.length)
      throw new Problem(selected.length ? 'Folders can’t be added. Select the files in them.' : 'Select some files in Finder first.')
    await showToast({
      style: Toast.Style.Animated,
      title: `Adding ${plural(files.length, 'file')}`,
    })
    const form = new FormData()
    for (const path of files) form.append('files', await openAsBlob(path), basename(path))
    await api.upload(form)
    await showHUD(files.length === 1 ? `Added: ${basename(files[0])}` : `Added ${files.length} files`)
  } catch (e) {
    await say(e, 'Couldn’t add the files')
  }
}
