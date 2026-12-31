import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { insideDrive } from '../lib/driveLinks'
import { linkClicked, setOpener } from '../lib/openLink'
import { lookingAtOne, openOver, overAt, readOver } from '../lib/over'
import { useLatest } from '../lib/useLatest'
import { useModules } from '../modules'
import { useOverKinds } from './overKinds'

/** Opens links to a note, a task, a person, a file in Drive, and things a module shows (`opens` in module.ts), over the page
 * they're on, wherever in the app they are. */
export function useOpenLinks() {
  const navigate = useNavigate()
  const { modules } = useModules()
  const kinds = useOverKinds()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const drive = !!caps.data?.gdrive_connected
  const open = useLatest((href: string, over = false) => {
    const file = drive ? insideDrive(href) : null
    if (file && 'folder' in file) {
      navigate(`/?view=drive&folder=${file.folder}`)
      return true
    }
    for (const found of [file, ...modules.map((m) => m.opens?.(href))]) {
      const [what] = found ? readOver(new URLSearchParams(found)).stack : []
      if (!what) continue
      if (kinds[what.kind]?.page && !over && !lookingAtOne()) return false
      openOver(navigate, what)
      return true
    }
    const what = overAt(href)
    if (what) {
      if (kinds[what.kind]?.page && !over && !lookingAtOne()) return false
      openOver(navigate, what)
      return true
    }
    // Something on a module's page, named in a note. A link on a page has its whole address and opens by itself.
    if (modules.some((m) => m.pages?.some((p) => href.startsWith(`${p.path}?`)))) {
      navigate(href)
      return true
    }
    return false
  })
  useEffect(() => {
    const stop = setOpener((href, over) => open.current(href, over))
    // Before the page's own handlers, some of which keep a link's click to themselves.
    const onClick = (e: MouseEvent) => {
      const href = linkClicked(e)
      if (href && open.current(href)) e.preventDefault()
    }
    document.addEventListener('click', onClick, true)
    return () => {
      stop()
      document.removeEventListener('click', onClick, true)
    }
  }, [open])
}
