/** Plain text as note HTML: blank lines separate paragraphs, single newlines become line breaks. */
export function textToHtml(text: string): string {
  const esc = (t: string) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  return text
    .split(/\n{2,}/)
    .map((p) => `<p>${esc(p).replace(/\n/g, '<br>')}</p>`)
    .join('')
}

/** The address if it is a web link, else ''. Note HTML can come from anywhere, and a javascript: link would run on click. */
export function webHref(href: string | null): string {
  return href && /^https?:\/\//i.test(href.trim()) ? href.trim() : ''
}
