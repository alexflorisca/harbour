/** The title that came with a shared address, or null when it only repeats the address or a file's name, as browsers
 * send for a PDF. */
export function givenTitle(title: string, url: string): string | null {
  const t = title.trim()
  if (!t || /^(https?:\/\/|www\.)\S+$/i.test(t)) return null
  const plain = url.replace(/^https?:\/\//i, '').replace(/[?#].*$/, '')
  let last = plain.split('/').pop() ?? ''
  try {
    last = decodeURIComponent(last)
  } catch {
    // Not percent-encoded text: compared as it is.
  }
  return t === last || t === plain || t === plain.split('/')[0] ? null : t
}
