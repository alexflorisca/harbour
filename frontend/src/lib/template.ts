/** Notes that start from a template, such as a recipe or a receipt (see backend/app/previews.py). */

export interface Template {
  /** The tag its notes carry. A new one is called "New" and its tag. */
  tag: string
  isBlank: (bodyHtml: string) => boolean
}

/** Whether a note has only what its template came with: its section headings, and fields still at "Label –". */
export function unfilled(html: string, headings: string[]) {
  const body = new DOMParser().parseFromString(html, 'text/html').body
  for (const h of body.querySelectorAll('h2')) if (headings.includes(h.textContent?.trim() ?? '')) h.remove()
  for (const label of body.querySelectorAll('strong')) if (/^\s*–/.test(label.nextSibling?.textContent ?? '')) label.remove()
  return !/[^\s–·]/.test(body.textContent ?? '')
}
