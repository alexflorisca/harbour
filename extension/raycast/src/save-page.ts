import { BrowserExtension, Clipboard, environment, showHUD, showToast, Toast } from '@raycast/api'
import { api, Problem, say } from './lib/harbour'

interface Page {
  url: string
  title?: string
  html?: string
}

/** The page in front in the browser, as it shows there, so one the person is signed in to works too. */
async function inBrowser(): Promise<Page | null> {
  if (!environment.canAccess(BrowserExtension)) return null
  try {
    const tab = (await BrowserExtension.getTabs()).find((t) => t.active && /^https?:/.test(t.url))
    if (!tab) return null
    const html = await BrowserExtension.getContent({
      tabId: tab.id,
      format: 'html',
    }).catch(() => undefined)
    return { url: tab.url, title: tab.title, html }
  } catch {
    return null
  }
}

async function onClipboard(): Promise<Page | null> {
  const text = (await Clipboard.readText())?.trim() ?? ''
  return /^https?:\/\/\S+$/.test(text) ? { url: text } : null
}

export default async function SavePage() {
  await showToast({ style: Toast.Style.Animated, title: 'Saving the page' })
  try {
    const page = (await inBrowser()) ?? (await onClipboard())
    if (!page) throw new Problem('Copy its address first, or install Raycast’s browser extension to save the page you’re on.')
    const saved = await api.clip(page)
    await showHUD(`${saved.existing ? 'Saved again' : 'Saved'}: ${saved.title || page.url}`)
  } catch (e) {
    await say(e, 'Couldn’t save the page')
  }
}
