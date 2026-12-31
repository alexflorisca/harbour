// Code blocks in notes: which language a block is written in, and tidying its layout to two-space indents.
import { common, createLowlight } from 'lowlight'

export const lowlight = createLowlight(common)

/** The languages offered in a code block's picker, by highlight.js name, with the name people know them by. */
export const LANGUAGES: Record<string, string> = {
  bash: 'Bash',
  c: 'C',
  cpp: 'C++',
  csharp: 'C#',
  css: 'CSS',
  diff: 'Diff',
  go: 'Go',
  graphql: 'GraphQL',
  xml: 'HTML / XML',
  ini: 'INI / TOML',
  java: 'Java',
  javascript: 'JavaScript',
  json: 'JSON',
  kotlin: 'Kotlin',
  less: 'Less',
  lua: 'Lua',
  makefile: 'Makefile',
  markdown: 'Markdown',
  objectivec: 'Objective-C',
  perl: 'Perl',
  php: 'PHP',
  plaintext: 'Plain text',
  python: 'Python',
  r: 'R',
  ruby: 'Ruby',
  rust: 'Rust',
  scss: 'SCSS',
  shell: 'Shell session',
  sql: 'SQL',
  swift: 'Swift',
  typescript: 'TypeScript',
  vbnet: 'Visual Basic',
  wasm: 'WebAssembly',
  yaml: 'YAML',
}

// Languages guessed from the code alone. Rarer ones (Visual Basic, Perl, WebAssembly…) are left to the picker: their
// loose rules match ordinary code in other languages, such as capitalised SQL reading as Visual Basic.
const DETECT = Object.keys(LANGUAGES).filter((l) => !['plaintext', 'vbnet', 'wasm', 'perl', 'objectivec', 'lua', 'r', 'less', 'makefile'].includes(l))

/** A language name from a Markdown fence or a pasted page, such as `ts` or `py`, as highlight.js calls it. */
export function languageName(name: string | null | undefined): string | null {
  if (!name) return null
  const lower = name.toLowerCase()
  const ALIASES: Record<string, string> = {
    html: 'xml',
    svg: 'xml',
    ts: 'typescript',
    js: 'javascript',
    mjs: 'javascript',
    py: 'python',
    rb: 'ruby',
    rs: 'rust',
    kt: 'kotlin',
    cs: 'csharp',
    'c++': 'cpp',
    golang: 'go',
    md: 'markdown',
    css3: 'css',
    text: 'plaintext',
    txt: 'plaintext',
    toml: 'ini',
    sh: 'bash',
    zsh: 'bash',
    console: 'shell',
    tsx: 'typescript',
    jsx: 'javascript',
    yml: 'yaml',
  }
  if (ALIASES[lower]) return ALIASES[lower]
  return lowlight.registered(lower) ? lower : null
}

// Telltale signs of the languages people paste most, checked in order before highlight.js's own guess, which is
// unreliable for a few lines (it reads capitalised SQL as Visual Basic, and a short arrow function as CSS).
const SIGNS: [string, (code: string) => boolean][] = [
  ['json', (c) => /^\s*[[{]/.test(c) && isJson(c)],
  ['php', (c) => /^\s*<\?php/.test(c)],
  ['xml', (c) => /^\s*</.test(c) && /<\/[\w:-]+>|\/>/.test(c)],
  ['bash', (c) => /^#!.*\b(ba|z)?sh\b/.test(c)],
  ['python', (c) => /^#!.*python/.test(c)],
  ['sql', (c) => /^\s*(select|insert\s+into|update|delete\s+from|create\s+(table|index|view)|alter\s+table|with\s+\w+\s+as)\b/i.test(c)],
  ['java', (c) => /\b(public|private|protected)\s+(static\s+)?(final\s+)?(class|void|interface)\b/.test(c) && /System\.out|import java\.|String\[\]|@Override/.test(c)],
  ['csharp', (c) => /\busing System\b|Console\.Write(Line)?\(|\bnamespace\s+[\w.]+\s*[{;]/.test(c)],
  ['python', (c) => /^\s*(def \w+\(.*\)\s*(->.*)?:|class \w+(\(.*\))?:|from [\w.]+ import |import \w+\s*$|elif\b|if __name__)/m.test(c)],
  ['go', (c) => /^package \w+/m.test(c) || /\bfmt\.\w+\(|\bfunc \(?\w+.*\) .*\{/.test(c) && /:=/.test(c)],
  ['rust', (c) => /\bfn \w+\(.*\)( -> .+)? \{|\blet mut\b|\bprintln!\(|\bimpl\b.*\{/.test(c)],
  ['swift', (c) => /^import (SwiftUI|UIKit|Foundation)\b/m.test(c) || /\bfunc \w+\(.*\)\s*(->\s*[\w?]+\s*)?\{/.test(c)],
  ['typescript', (c) => /\binterface \w+\s*\{|\btype \w+\s*=|\w\??:\s*(string|number|boolean|unknown|any)\b|\bas const\b|<\w+>\(/.test(c) && /[;{}=]/.test(c)],
  ['javascript', (c) => /\b(const|let|var)\s+[\w{[]|=>|\bconsole\.\w+\(|\bfunction\b\s*\w*\s*\(|\brequire\(|^import .+ from ['"]|^export (default )?/m.test(c)],
  ['css', (c) => /^[^\n{]*\{\s*\n?\s*[\w-]+\s*:\s*[^;\n]+;/m.test(c) || /^\s*@(media|import|keyframes)\b/m.test(c)],
  ['yaml', (c) => {
    const lines = c.split('\n').filter((l) => l.trim())
    return lines.length > 1 && lines.every((l) => /^\s*(- |#|[\w.-]+:(\s|$)|---)/.test(l))
  }],
]

function isJson(code: string) {
  try {
    JSON.parse(code)
    return true
  } catch {
    return false
  }
}

/** The language some code looks like it's written in, or null when it's too short or too plain to tell. */
export function detectLanguage(code: string): string | null {
  if (code.trim().length < 8) return null
  for (const [language, looks] of SIGNS) if (looks(code)) return language
  const { language, relevance } = lowlight.highlightAuto(code, { subset: DETECT }).data ?? {}
  // highlight.js scores every language; a low score means a sentence or two of prose matched a few keywords.
  return language && (relevance ?? 0) >= 5 ? language : null
}

// Prettier knows these languages; it's only downloaded when a block in one of them is first tidied.
const PRETTIER: Record<string, string> = {
  javascript: 'babel',
  typescript: 'typescript',
  json: 'json',
  css: 'css',
  scss: 'scss',
  less: 'less',
  graphql: 'graphql',
  markdown: 'markdown',
  yaml: 'yaml',
}

// Each parser's plugins, fetched only when a block in that language is first tidied (TypeScript's alone is ~900 KB).
const PLUGINS: Record<string, () => Promise<unknown>[]> = {
  babel: () => [import('prettier/plugins/babel'), import('prettier/plugins/estree')],
  json: () => [import('prettier/plugins/babel'), import('prettier/plugins/estree')],
  typescript: () => [import('prettier/plugins/typescript'), import('prettier/plugins/estree')],
  css: () => [import('prettier/plugins/postcss')],
  scss: () => [import('prettier/plugins/postcss')],
  less: () => [import('prettier/plugins/postcss')],
  graphql: () => [import('prettier/plugins/graphql')],
  markdown: () => [import('prettier/plugins/markdown')],
  yaml: () => [import('prettier/plugins/yaml')],
}

async function prettier(code: string, parser: string): Promise<string> {
  const [{ format }, ...plugins] = await Promise.all([import('prettier/standalone'), ...PLUGINS[parser]()])
  return format(code, { parser, plugins: plugins as never[], tabWidth: 2, useTabs: false })
}

/**
 * Lays code out with two-space indents. Languages Prettier knows are formatted fully; for the rest, and for code
 * Prettier can't read (half written, or a fragment), each line keeps its depth but is re-indented in steps of two.
 */
export async function formatCode(code: string, language: string | null): Promise<string> {
  const parser = language ? PRETTIER[language] : undefined
  if (parser) {
    try {
      return (await prettier(code, parser)).replace(/\n+$/, '')
    } catch {
      // Not valid in that language yet: fall back to fixing the indents.
    }
  }
  return reindent(code)
}

/** Re-indents code in steps of two spaces, keeping each line's depth, and trims the space no one meant to type. */
export function reindent(code: string, tabWidth = 2): string {
  const lines = code.replace(/\r\n?/g, '\n').split('\n').map((line) => line.replace(/\s+$/, ''))
  while (lines.length && !lines[0]) lines.shift()
  while (lines.length && !lines[lines.length - 1]) lines.pop()
  const indents = lines.filter(Boolean).map((line) => {
    const lead = line.match(/^[ \t]*/)![0]
    // A tab is one step, whatever width it was shown at.
    return lead.replace(/\t/g, ' '.repeat(tabWidth === 2 ? 4 : tabWidth)).length
  })
  const base = indents.length ? Math.min(...indents) : 0
  const steps = indents.map((n) => n - base).filter((n) => n > 0)
  // The step the code was written with: 4 in most Python, 2 in most JavaScript, 3 now and then. A step of 1 is
  // usually alignment (a continued argument list, a comment's star), which can't be re-indented safely.
  const step = steps.length ? steps.reduce(gcd) : 0
  let i = 0
  return lines
    .map((line) => {
      if (!line) return line
      const depth = indents[i++] - base
      const body = line.replace(/^[ \t]*/, '')
      const width = step >= 2 ? (depth / step) * 2 : depth
      return ' '.repeat(width) + body
    })
    .join('\n')
}

function gcd(a: number, b: number): number {
  return b ? gcd(b, a % b) : a
}

/** The indent to start a new line with after `line`: the same, or one step more after an opening bracket or colon. */
export function nextIndent(line: string): string {
  const lead = line.match(/^ */)![0]
  return /[{[(:]\s*$/.test(line) || /=>\s*$/.test(line) ? lead + '  ' : lead
}
