import clsx from 'clsx'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { serverUrl } from '@/api'
import { LinkedText } from '@/components/LinkedText'
import { driveLink, driveName } from '@/lib/driveLinks'
import { useKeysBack } from '@/lib/frameKeys'
import { openLink as openWeb } from '@/lib/openLink'
import { linkPhones } from '@/lib/phones'
import { useLatest } from '@/lib/useLatest'
import { darken } from './darken'
import { BODY_SIZE, fitter } from './fit'

/** One message's body: its own HTML in a frame that can't run anything, else its text with links. */
export function MessageBody({
  html,
  designed,
  text,
  onLink,
}: {
  html?: string
  designed?: boolean
  text: string
  /** Tried first with a link that's tapped: true when it has been dealt with. */
  onLink?: (href: string) => boolean
}) {
  const scale = useTextScale()
  // A new size starts from the message as sent.
  if (html) return <HtmlBody key={scale} html={html} designed={!!designed} scale={scale} onLink={onLink} />
  return (
    <div className="mt-2">
      <LinkedText text={text} />
    </div>
  )
}

/** Colours a written (not designed) message borrows from the page, so it reads like the rest of Harbour. */
function pageColours() {
  // Read through an element, so each colour comes back as rgb() whatever form the theme writes it in.
  const probe = document.createElement('span')
  document.body.appendChild(probe)
  const read = (name: string, fallback: string) => {
    probe.style.color = `var(${name}, ${fallback})`
    return getComputedStyle(probe).color
  }
  const colours = {
    ink: read('--color-ink', '#222'), muted: read('--color-muted', 'gray'), accent: read('--color-accent', '#6d28d9'),
    line: read('--color-line', '#ddd'), panel: read('--color-panel', '#fff'),
  }
  probe.remove()
  return colours
}

/** Whether the app is in dark mode now, following the theme as it changes. */
function useDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  useEffect(() => {
    const root = document.documentElement
    const watch = new MutationObserver(() => setDark(root.classList.contains('dark')))
    watch.observe(root, { attributes: true, attributeFilter: ['class', 'data-palette'] })
    return () => watch.disconnect()
  }, [])
  return dark
}

const textScale = () => Number(document.documentElement.style.getPropertyValue('--ui-scale')) || 1

/** How much bigger or smaller the text size setting makes the app, following it as it changes. */
function useTextScale() {
  const [scale, setScale] = useState(textScale)
  useEffect(() => {
    const watch = new MutationObserver(() => setScale(textScale()))
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['style'] })
    return () => watch.disconnect()
  }, [])
  return scale
}

/** Pictures embedded in the email are served by Harbour, which may be on another address than the page. */
const withServer = (html: string) => html.replace(/src="(\/api\/mail\/[^"]+)"/g, (_, path: string) => `src="${serverUrl(path)}"`)

function frameDoc(html: string, designed: boolean, dark: boolean) {
  const c = pageColours()
  const base = designed
    ? `html{background:${dark ? c.panel : '#fff'};color:#222}body{margin:0;padding:16px}`
    : `html{background:transparent;color:${c.ink};color-scheme:light dark}body{margin:0;padding:0}a{color:${c.accent}}blockquote{margin:0 0 0 .5em;padding-left:.75em;border-left:2px solid ${c.line};color:${c.muted}}`
  // No script can run in the frame (it has no allow-scripts); this also keeps it from loading anything but pictures and styles.
  const csp = `default-src 'none'; img-src https: http: data:; style-src 'unsafe-inline' https: http:; font-src https: http: data:`
  return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${csp}"><meta name="referrer" content="no-referrer"><base target="_blank"><style>
${base}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%;touch-action:pan-x pan-y}
body{font:${BODY_SIZE}px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;overflow-wrap:break-word}
img{max-width:100%;height:auto}
pre{white-space:pre-wrap}
p:first-child{margin-top:0}
</style></head><body>${withServer(html)}</body></html>`
}

/** Open a link tapped in a message: an address to write to in Harbour, web pages in the browser, phone numbers in their app. */
function openLink(e: MouseEvent, onLink?: (href: string) => boolean) {
  const target = e.target as Element | null
  const link = target?.closest?.('a[href]') as HTMLAnchorElement | null
  if (!link) return
  const href = link.getAttribute('href') ?? ''
  // A jump within the message stays in it.
  if (href.startsWith('#')) return
  e.preventDefault()
  if (/^(https?|mailto|tel):/i.test(link.href) && !onLink?.(link.href)) openWeb(link.href)
}

/** Shows each Drive address written out in a message as the name of the file it opens. Links with their own words keep them. */
function nameDriveLinks(d: Document, qc: QueryClient, named: () => void) {
  d.querySelectorAll<HTMLAnchorElement>('a[href*=".google.com/"]').forEach((a) => {
    // The link's own address, not the one in its words, is where a tap goes.
    const link = driveLink(a.href)
    if (!link || a.childElementCount || !/^https?:\/\/\S+$/.test(a.textContent.trim())) return
    // Off the page before it is measured, so the message isn't left with room for a long address.
    a.textContent = link.kind
    void driveName(qc, link).then((name) => {
      a.textContent = name
      named()
    })
  })
}

function HtmlBody({
  html,
  designed,
  scale,
  onLink,
}: {
  html: string
  designed: boolean
  scale: number
  onLink?: (href: string) => boolean
}) {
  // What a tap does can change without the message being drawn again.
  const linked = useLatest(onLink)
  const ref = useRef<HTMLIFrameElement>(null)
  useKeysBack(ref)
  const [height, setHeight] = useState(120)
  const dark = useDark()
  const qc = useQueryClient()
  // Reading the theme's colours makes the browser restyle the page, so only when the message or theme changes.
  const doc = useMemo(() => frameDoc(html, designed, dark), [html, designed, dark])

  useEffect(() => {
    const frame = ref.current
    if (!frame) return
    const onClick = (e: MouseEvent) => openLink(e, linked.current)
    // Keys pressed after a click in the message still reach Harbour's shortcuts.
    const onKey = (e: KeyboardEvent) => {
      const again = new KeyboardEvent('keydown', {
        key: e.key,
        code: e.code,
        metaKey: e.metaKey,
        ctrlKey: e.ctrlKey,
        altKey: e.altKey,
        shiftKey: e.shiftKey,
        repeat: e.repeat,
        bubbles: true,
        cancelable: true,
      })
      if (!frame.dispatchEvent(again)) e.preventDefault()
    }
    let observer: ResizeObserver | null = null
    let fitText: ((room: number) => void) | null = null
    let queued = 0
    const fit = () => {
      const d = frame.contentDocument
      if (!d?.body || !fitText) return
      fitText(frame.clientWidth)
      // Zoom is part of layout, so the height measured now is already the shrunk one.
      setHeight(Math.ceil(d.documentElement.scrollHeight) + 2)
    }
    // A newsletter's pictures arrive in a burst; fit once for all that came since the last frame.
    const refit = () => {
      cancelAnimationFrame(queued)
      queued = requestAnimationFrame(fit)
    }
    const onLoad = () => {
      const d = frame.contentDocument
      if (!d?.body) return
      // Links open from the reader itself, the way the rest of Harbour opens them. A link followed inside the
      // sandboxed frame goes nowhere in the Android app's web view, which has no new windows to give it.
      d.addEventListener('click', onClick)
      d.addEventListener('keydown', onKey)
      nameDriveLinks(d, qc, refit)
      // A designed message keeps its own colours; a written one's links look like Harbour's.
      linkPhones(d.body, designed ? 'color:inherit;text-decoration:underline' : '')
      // In dark mode the message takes the theme's colours: dark backgrounds, light text, readable links.
      if (dark) darken(d, pageColours())
      fitText = fitter(d, scale)
      fit()
      observer?.disconnect()
      observer = new ResizeObserver(refit)
      observer.observe(d.body)
      d.querySelectorAll('img').forEach((img) => img.addEventListener('load', refit))
    }
    frame.addEventListener('load', onLoad)
    if (frame.contentDocument?.readyState === 'complete' && frame.contentDocument.body?.childNodes.length) onLoad()
    return () => {
      frame.contentDocument?.removeEventListener('click', onClick)
      frame.contentDocument?.removeEventListener('keydown', onKey)
      frame.removeEventListener('load', onLoad)
      observer?.disconnect()
      cancelAnimationFrame(queued)
    }
  }, [doc, designed, dark, scale, qc, linked])

  return (
    <div className={designed ? clsx('mt-2 overflow-hidden rounded-xl ring-1 ring-line/60', dark ? 'bg-panel' : 'bg-white') : 'mt-2'}>
      <iframe
        ref={ref}
        title="Message"
        srcDoc={doc}
        // Same origin lets the reader measure the message's height; with no allow-scripts nothing in it can run.
        sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
        referrerPolicy="no-referrer"
        className="block w-full border-0"
        style={{ height }}
      />
    </div>
  )
}
