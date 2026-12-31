/**
 * Typed note text kept on this device until the server has it, so a save that fails while offline isn't lost
 * when the note is closed or the app reloaded.
 */

type Draft = { html: string; version?: string }

const key = (id: string) => `recall:draft:${id}`

export function keepDraft(id: string, html: string, version?: string) {
  try {
    localStorage.setItem(key(id), JSON.stringify({ html, version }))
  } catch {
    /* storage full or unavailable: the save itself still goes ahead */
  }
}

export function getDraft(id: string): Draft | null {
  try {
    const raw = localStorage.getItem(key(id))
    return raw ? (JSON.parse(raw) as Draft) : null
  } catch {
    return null
  }
}

/** Forgets the draft once `html` has been saved, unless newer text was typed since. */
export function clearDraft(id: string, html?: string) {
  const draft = getDraft(id)
  if (draft && (html === undefined || draft.html === html)) localStorage.removeItem(key(id))
}

/** Whether two bodies are the same once both are parsed, so quoting and spacing differences don't count. */
export function sameHtml(a: string, b: string) {
  const parsed = (html: string) =>
    new DOMParser().parseFromString(html, 'text/html').body.innerHTML.replace(/>\s+</g, '><').trim()
  return a === b || parsed(a) === parsed(b)
}
