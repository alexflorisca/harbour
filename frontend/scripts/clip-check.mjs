// Checks the web clipper on real pages: each page is opened in Chromium, snapshotted as the bookmarklet and
// extension do (src/lib/snapshot.js), run through the backend's article finder, and the clip is drawn as notes
// draw it. Writes, per page, the snapshot, the clip and screenshots of the page and the clip to the out folder.
//
//   node scripts/clip-check.mjs urls.txt out/ [path to python with the backend's packages]
//
// With --evernote db.sqlite, instead lays out a sample of web clips imported from Evernote (as the startup job
// does) and draws each before and after.
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const backend = resolve(here, '../../backend')
const snapshot = readFileSync(join(here, '../src/lib/snapshot.js'), 'utf8')
const pageCss = readFileSync(join(here, '../src/components/webClip.ts'), 'utf8').match(/const PAGE_CSS = `([\s\S]*?)`/)[1]

const args = process.argv.slice(2)
const evernote = args.indexOf('--evernote')
const dbPath = evernote >= 0 ? args.splice(evernote, 2)[1] : null
const [list, outDir = 'clip-check', python = 'python3'] = args
mkdirSync(outDir, { recursive: true })

function py(code, input) {
  return execFileSync(python, ['-c', code], { cwd: backend, input, maxBuffer: 1 << 28, env: { ...process.env, PYTHONPATH: backend } }).toString()
}

const FIND = `
import json, sys
from app import article
from app.clipper import _drop_repeated_title
job = json.load(sys.stdin)
out = article.find_article(job["html"], job["url"])
print(json.dumps(_drop_repeated_title(out, job["title"]) if out else None))
`

function shell(html, title) {
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;')
  return `<!doctype html><meta charset=utf-8><body style="margin:0;background:#f4f4f6;font-family:system-ui">
<div style="max-width:760px;margin:24px auto;padding:0 16px"><h1 style="font-size:22px">${esc(title || '')}</h1>
<div style="border-radius:16px;box-shadow:0 0 0 1px #ddd"><div><template shadowrootmode="open"><style>${pageCss}</style>
<div class="page">${html}</div></template></div></div></div></body>`
}

const browser = await chromium.launch({
  channel: process.env.CLIP_CHECK_CHANNEL || undefined,
  executablePath: process.env.CLIP_CHECK_BROWSER || undefined,
})
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } })
const page = await context.newPage()

// Clips are drawn in a tab of their own, away from the sites' security rules, and at most 12,000 px tall.
async function draw(html, title, file) {
  const tab = await context.newPage()
  await tab.setViewportSize({ width: 820, height: 900 })
  await tab.setContent(shell(html, title), { waitUntil: 'load', timeout: 30000 }).catch(() => {})
  await tab.waitForTimeout(500)
  const height = await tab.evaluate(() => document.documentElement.scrollHeight)
  await tab.screenshot({ path: file, type: 'jpeg', quality: 60, clip: { x: 0, y: 0, width: 820, height: Math.min(height, 12000) } })
  report.push(`   drawn ${height} px tall`)
  await tab.close()
}

const report = []
if (dbPath) {
  const sample = JSON.parse(py(`
import json, random, sqlite3
from app import article
c = sqlite3.connect("file:${dbPath}?mode=ro", uri=True)
rows = c.execute("SELECT id, title, body_html FROM items WHERE source='evernote' AND trashed_at IS NULL AND body_html LIKE '%style=%'").fetchall()
clips = [r for r in rows if article.evernote_clip_url(r[2])]
random.seed(7)
out = []
for id_, title, body in random.sample(clips, min(int("${list || 25}"), len(clips))):
    new = article.reformat_evernote_clip(body)
    out.append({"id": id_, "title": title, "before": body, "after": new})
print(json.dumps({"total": len(clips), "sample": out}))
`))
  report.push(`Evernote clips found: ${sample.total}`)
  for (const [i, s] of sample.sample.entries()) {
    const n = String(i + 1).padStart(2, '0')
    writeFileSync(join(outDir, `${n}.after.html`), s.after ?? '')
    await draw(s.before, s.title, join(outDir, `${n}.before.jpg`))
    if (s.after) await draw(s.after, s.title, join(outDir, `${n}.after.jpg`))
    report.push(`${n} ${s.title} | ${s.before.length} -> ${s.after ? s.after.length : 'not changed'}`)
  }
} else {
  const urls = readFileSync(list, 'utf8').split('\n').map((l) => l.trim()).filter((l) => l && !l.startsWith('#'))
  for (const [i, url] of urls.entries()) {
    const n = String(i + 1).padStart(2, '0')
    try {
      await page.setViewportSize({ width: 1280, height: 900 })
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 })
      await page.waitForTimeout(3000)
      // Pictures that load as you scroll.
      await page.evaluate(async () => {
        for (let y = 0; y < document.body.scrollHeight; y += 800) {
          window.scrollTo(0, y)
          await new Promise((r) => setTimeout(r, 120))
        }
        window.scrollTo(0, 0)
      })
      await page.screenshot({ path: join(outDir, `${n}.page.jpg`), type: 'jpeg', quality: 60 })
      const started = Date.now()
      const html = await page.evaluate(`${snapshot};harbourSnapshot()`)
      const took = Date.now() - started
      const title = await page.title()
      writeFileSync(join(outDir, `${n}.snapshot.html`), html)
      const clip = JSON.parse(py(FIND, JSON.stringify({ html, url, title })))
      writeFileSync(join(outDir, `${n}.clip.html`), clip ?? '')
      if (clip) await draw(clip, title, join(outDir, `${n}.clip.jpg`))
      report.push(`${n} ${url} | snapshot ${Math.round(html.length / 1024)} KB in ${took} ms | clip ${clip ? Math.round(clip.length / 1024) + ' KB' : 'NONE'}`)
    } catch (e) {
      report.push(`${n} ${url} | FAILED ${String(e).split('\n')[0]}`)
    }
  }
}
writeFileSync(join(outDir, 'report.txt'), report.join('\n') + '\n')
console.log(report.join('\n'))
await browser.close()
