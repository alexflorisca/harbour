// Text copied from ChatGPT, Claude, a README or an Obsidian note arrives as plain Markdown. These patterns pick it
// out, so it can be pasted as formatted text instead of showing its # and ** marks.
const BLOCK = [
  /^#{1,6}\s+\S/m, // heading
  /^\s*[-*+]\s+\[[ xX]\]\s/m, // checklist
  /^\s*```/m, // code fence
  /^\s*>\s+\S/m, // quote
  /^\s*\|.*\|\s*\n\s*\|?\s*:?-{3,}/m, // table with its separator row
]
const LIST_ITEM = /^\s*(?:[-*+]|\d+[.)])\s+\S/gm
const INLINE = [
  /\*\*[^*\n]+\*\*/, // bold
  /\[[^\]\n]+\]\((?:https?:\/\/|mailto:)[^)\s]+\)/, // link
  /`[^`\n]+`/, // inline code
]

/** Whether plain text is Markdown worth formatting, rather than prose that happens to hold a * or a dash. */
export function looksLikeMarkdown(text: string): boolean {
  if (BLOCK.some((re) => re.test(text))) return true
  if ((text.match(LIST_ITEM)?.length ?? 0) >= 2) return true
  return INLINE.some((re) => re.test(text))
}

/**
 * Tidies Markdown written from a note for pasting into another app: drops escapes no reader needs (snake\_case,
 * 5 \* 3) and the runs of blank lines tables leave.
 */
export function tidyMarkdown(md: string): string {
  return md
    .replace(/(?<=\w)\\_(?=\w)/g, '_')
    .replace(/(?<=\s)\\\*(?=\s)/g, '*')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}
