import { useMutation, useQuery } from '@tanstack/react-query'
import { Check, FileText, Globe, Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import NotebookSelect from '../components/NotebookSelect'
import TagInput from '../components/TagInput'
import { announceChange } from '../lib/changes'
import { givenTitle } from '../lib/clipTitle'
import { bytes } from '../lib/format'
import { clipLabel } from '../modules'
import snapshotSource from '../lib/snapshot.js?raw'

interface Page {
  url: string
  title: string
  selection: string
  html?: string
}

/** The notebook clips last went to, offered again for the next one. */
const NOTEBOOK_KEY = 'harbour-clip-notebook'

/** Reads a page the Chrome extension handed over: its script runs inside this window, which no other site's can. */
function extensionPage(d: unknown): Page | null {
  if (!d || typeof d !== 'object') return null
  const o = d as Record<string, unknown>
  if (typeof o.url !== 'string') return null
  return {
    url: o.url,
    title: typeof o.title === 'string' ? o.title : '',
    selection: typeof o.selection === 'string' ? o.selection : '',
    html: typeof o.html === 'string' ? o.html : undefined,
  }
}

declare global {
  interface Window {
    harbourExtensionPage?: unknown
  }
}

/** The small window the bookmarklet opens: the page it was clicked on arrives by postMessage, and is saved on a click
 * so that no other site can add notes by opening this window. */
export default function ClipPage() {
  const [params] = useSearchParams()
  const [page, setPage] = useState<Page | null>(() => {
    const url = params.get('url')
    return url
      ? {
          url,
          title: params.get('title') ?? '',
          selection: params.get('text') ?? '',
        }
      : null
  })
  const fromExtension = params.get('from') === 'extension'
  const [waiting, setWaiting] = useState(!page && (!!window.opener || fromExtension))
  const [notebook, setNotebook] = useState<string | null>(() => localStorage.getItem(NOTEBOOK_KEY) || null)
  const [tags, setTags] = useState<string[]>([])
  const [typedTitle, setTypedTitle] = useState<string | null>(null)
  // A page handed over by a browser comes with its title. For a bare address, such as one shared from a phone, the
  // server looks at what's there.
  const bare = page?.html === undefined ? page?.url : undefined
  const look = useQuery({
    queryKey: ['clip-look', bare],
    queryFn: () => api.clipLook(bare!),
    enabled: !!bare,
    retry: false,
    staleTime: Infinity,
  })
  const file = look.data?.file
  const title = typedTitle ?? (page && givenTitle(page.title, page.url)) ?? look.data?.title ?? ''
  const save = useMutation({
    mutationFn: (p: Page) => api.clip({ ...p, title: file ? '' : title, notebook_id: notebook ?? undefined, tags }),
    onSuccess: () => {
      announceChange()
      if (notebook) localStorage.setItem(NOTEBOOK_KEY, notebook)
      else localStorage.removeItem(NOTEBOOK_KEY)
      // The extension closes its own window when told; a window the bookmarklet opened can close itself.
      window.dispatchEvent(new Event('harbour-clip-saved'))
      if (window.opener) setTimeout(() => window.close(), 1500)
    },
  })

  // The Chrome extension sets the page on this window, before or after it loads, and says so with an event.
  useEffect(() => {
    if (!fromExtension) return
    const take = () => {
      const p = extensionPage(window.harbourExtensionPage)
      if (!p) return
      delete window.harbourExtensionPage
      // Handed over twice, the second copy mustn't undo a title already being edited.
      setPage((had) => had ?? p)
      setWaiting(false)
    }
    take()
    window.addEventListener('harbour-extension-page', take)
    const t = setTimeout(() => setWaiting(false), 8000)
    return () => {
      window.removeEventListener('harbour-extension-page', take)
      clearTimeout(t)
    }
  }, [fromExtension])

  useEffect(() => {
    if (page || !window.opener) return
    const onMessage = (e: MessageEvent) => {
      const d = e.data
      if (e.source !== window.opener || !d || typeof d.url !== 'string') return
      // Only accept a page from the site it claims to be, so one site can't save content under another's address.
      let claimed: string
      try {
        claimed = new URL(d.url).origin
      } catch {
        return
      }
      if (claimed !== e.origin) return
      setPage({
        url: d.url,
        title: typeof d.title === 'string' ? d.title : '',
        selection: typeof d.selection === 'string' ? d.selection : '',
        html: typeof d.html === 'string' ? d.html : undefined,
      })
      setWaiting(false)
    }
    window.addEventListener('message', onMessage)
    // Only a ready signal goes out, never data, so any origin may receive it.
    window.opener.postMessage('recall-ready', '*')
    const t = setTimeout(() => setWaiting(false), 4000)
    return () => {
      window.removeEventListener('message', onMessage)
      clearTimeout(t)
    }
  }, [page])

  const [manualUrl, setManualUrl] = useState('')

  return (
    <main className="flex h-full flex-col bg-panel p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))]">
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col">
        <div className="mb-4 flex items-center gap-2 pt-[env(safe-area-inset-top)]">
          <Globe size={16} className="text-accent" />
          <h1 className="font-semibold">Save to Harbour</h1>
          {!window.opener && !fromExtension && (
            <a href="/" className="ml-auto text-sm text-faint hover:text-ink">
              Cancel
            </a>
          )}
        </div>
        {save.isSuccess ? (
          <div className="flex flex-1 flex-col items-center justify-center text-center">
            <div className="grid size-12 place-items-center rounded-full bg-accent text-white">
              <Check size={22} />
            </div>
            <p className="mt-3 font-medium">{save.data.existing ? 'Already in Harbour' : (clipLabel(save.data) ?? 'Saved')}</p>
            <a
              href={`/?item=${save.data.id}`}
              target={window.opener || fromExtension ? '_blank' : undefined}
              rel="noreferrer"
              className="mt-1 text-sm text-accent hover:underline"
            >
              Open it
            </a>
          </div>
        ) : waiting ? (
          <Loader2 className="m-auto animate-spin text-faint" />
        ) : page ? (
          <form
            className="flex flex-1 flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate(page)
            }}
          >
            {file ? (
              <div className="flex items-start gap-2.5 rounded-lg border border-line px-3 py-2">
                <FileText size={16} className="mt-0.5 shrink-0 text-faint" />
                <div className="min-w-0">
                  <p className="font-medium break-words">{file}</p>
                  <p className="text-sm text-muted">
                    {look.data?.size ? `${bytes(look.data.size)}. ` : ''}Harbour names it from its text once it’s saved.
                  </p>
                </div>
              </div>
            ) : (
              <input
                value={title}
                onChange={(e) => setTypedTitle(e.target.value)}
                placeholder={look.isFetching ? 'Finding the title…' : 'Title'}
                aria-label="Title"
                autoFocus={!bare}
                className="field font-medium"
              />
            )}
            <p className="truncate text-xs text-faint">
              <span className="font-medium text-muted">{hostOf(page.url)}</span> · {page.url}
            </p>
            {page.selection.trim() && (
              <blockquote className="line-clamp-6 border-l-2 border-accent pl-3 text-sm text-muted">{page.selection}</blockquote>
            )}
            <div className="flex flex-wrap items-center gap-1.5">
              <NotebookSelect value={notebook} onChange={setNotebook} />
              <TagInput value={tags} onChange={setTags} />
            </div>
            {save.isError && <p className="text-sm text-danger">{(save.error as Error).message}</p>}
            <button type="submit" disabled={save.isPending} className="btn-primary mt-auto flex">
              {save.isPending && <Loader2 size={15} className="animate-spin" />} {file ? 'Save file' : 'Save page'}
            </button>
          </form>
        ) : (
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              if (manualUrl.trim()) setPage({ url: manualUrl.trim(), title: '', selection: '' })
            }}
          >
            <p className="text-sm text-muted">Paste the address of a page to save.</p>
            <input
              value={manualUrl}
              onChange={(e) => setManualUrl(e.target.value)}
              type="url"
              aria-label="The page’s address"
              placeholder="https://"
              autoFocus
              className="field"
            />
            <button type="submit" className="btn-primary">
              Continue
            </button>
          </form>
        )}
      </div>
    </main>
  )
}

function hostOf(url: string): string {
  try {
    return new URL(url).host
  } catch {
    return ''
  }
}

/** The bookmarklet: opens the clip window and hands it this page once it says it is ready. */
export function bookmarklet(origin: string): string {
  const o = JSON.stringify(origin)
  // One line: the snapshot's block comments go, and the whole is percent-encoded so nothing in it ends the address.
  const snapshot = snapshotSource.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s*\n\s*/g, ' ')
  const code =
    '(()=>{' +
    snapshot +
    `const o=${o};const w=window.open(o+'/clip','recall_clip','width=440,height=560');` +
    "if(!w){alert('Allow pop-ups to save pages to Harbour');return}" +
    'let html;try{html=harbourSnapshot()}catch(e){html=document.documentElement.outerHTML}' +
    'const d={url:location.href,title:document.title,selection:String(getSelection()),html};' +
    "const h=e=>{if(e.source===w&&e.origin===o&&e.data==='recall-ready'){w.postMessage(d,o);removeEventListener('message',h)}};" +
    "addEventListener('message',h)})()"
  return 'javascript:' + encodeURIComponent(code)
}
