// Tries the built Windows or Linux app against a running Harbour server, through its real window:
//   node desktop/test/try.mjs <harbour-desktop> <server address> <token>
// Windows: needs Playwright (from frontend/), which drives WebView2. Linux: needs WebKitWebDriver (webkit2gtk-driver),
// xdotool, a display (Xvfb with a window manager will do) and a sound server.
// It uses the app's own settings folder, so it refuses to run where the app has already been set up.
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { chmodSync, existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { homedir, tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'

const [app, server, token] = process.argv.slice(2)
const WINDOWS = process.platform === 'win32'
const settings = join(WINDOWS ? process.env.APPDATA : (process.env.XDG_CONFIG_HOME ?? join(homedir(), '.config')), 'app.harbour.Harbour')
const downloads = join(homedir(), 'Downloads')
const scratch = mkdtempSync(join(tmpdir(), 'harbour-try-'))
const shots = process.env.HARBOUR_SHOTS
if (existsSync(join(settings, 'server.txt'))) throw new Error(`${settings} is in use: this test starts from a fresh install`)

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
async function until(what, check, seconds = 30) {
  const end = Date.now() + seconds * 1000
  for (let last; ; await sleep(200)) {
    try {
      const found = await check()
      if (found) return found
    } catch (e) {
      last = e
    }
    if (Date.now() > end) throw new Error(`timed out waiting for: ${what}`, { cause: last })
  }
}
async function step(name, run) {
  await run()
  console.log(`ok  ${name}`)
}
const api = async (path, options = {}) => {
  const res = await fetch(server + path, { ...options, headers: { Authorization: `Bearer ${token}`, ...options.headers } })
  assert.ok(res.ok, `${path}: ${res.status}`)
  return res.json()
}

// --- Driving the window. `main(code)` runs a function's body in the main window. ---

async function windows() {
  const { chromium } = await import('../../frontend/node_modules/@playwright/test/index.mjs')
  const port = 9333
  const env = {
    ...process.env,
    // A pretend microphone, as test machines have none. Permission is still asked for. An app run by an administrator
    // ignores this, so there the same words go in the registry: see desktop.yml.
    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port} --use-fake-device-for-media-stream`,
  }
  const started = spawn(app, [], { env, stdio: 'inherit' })
  started.on('exit', (code) => console.log(`the app stopped (${code})`))
  const powershell = (code) => execFileSync('powershell', ['-NoProfile', '-Command', code], { encoding: 'utf8' }).trim()
  const desktop = (name) => powershell(`Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $size = [Windows.Forms.SystemInformation]::VirtualScreen
    $picture = New-Object Drawing.Bitmap $size.Width, $size.Height
    [Drawing.Graphics]::FromImage($picture).CopyFromScreen($size.Location, [Drawing.Point]::Empty, $size.Size)
    $picture.Save('${join(shots ?? scratch, name)}.png')`)
  // Playwright would otherwise take the downloads for itself.
  const browser = await until('the app to start', () => chromium.connectOverCDP(`http://127.0.0.1:${port}`, { noDefaults: true }), 60).catch((e) => {
    desktop('did-not-start')
    console.log(powershell('Get-CimInstance Win32_Process | Where-Object Name -match "harbour|webview" | Format-List Name, CommandLine | Out-String -Width 2000'))
    throw e
  })
  const pages = () => browser.contexts().flatMap((c) => c.pages())
  const capture = () => pages().find((p) => new URL(p.url()).pathname === '/capture')
  const mainPage = () => pages().find((p) => p !== capture())
  const visible = (title) =>
    powershell(`Add-Type 'using System; using System.Text; using System.Runtime.InteropServices; public class W {
      [DllImport("user32.dll")] public static extern IntPtr FindWindow(string c, string t);
      [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h); }'
      [W]::IsWindowVisible([W]::FindWindow([NullString]::Value, '${title}'))`) === 'True'
  return {
    main: (code) => mainPage().evaluate(`(async () => { ${code} })()`),
    click: (selector) => mainPage().click(selector),
    shot: async (name) => shots && (await mainPage().screenshot({ path: join(shots, `${name}.png`) })),
    visible,
    open: (link) => execFileSync(app, [link], { env }),
    async writeNote(text) {
      const page = await until('the quick note window', capture)
      await page.fill('textarea', text)
      if (shots) await page.screenshot({ path: join(shots, 'quick-note.png') })
      await page.press('textarea', 'Control+Enter')
    },
    async escape() {
      await capture().keyboard.press('Escape')
    },
    pressShortcut: () => powershell(`(New-Object -ComObject WScript.Shell).SendKeys('^%n')`),
    openedOutside: (address) =>
      powershell(`(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -like '*${address}*' -and
        $_.CommandLine -notlike '*powershell*' } | Measure-Object).Count`) !== '0',
    close: () => powershell(`(Get-Process harbour-desktop | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1).CloseMainWindow()`),
    running: () => powershell('(Get-Process harbour-desktop -ErrorAction SilentlyContinue | Measure-Object).Count') !== '0',
    stop: () => execFileSync('taskkill', ['/IM', 'harbour-desktop.exe', '/F', '/T'], { stdio: 'ignore' }),
  }
}

async function linux() {
  // Stands in for the browser: writes down what it was asked to open.
  const opened = join(scratch, 'opened')
  writeFileSync(join(scratch, 'xdg-open'), `#!/bin/sh\necho "$1" >>'${opened}'\n`)
  chmodSync(join(scratch, 'xdg-open'), 0o755)
  const env = { ...process.env, TAURI_WEBVIEW_AUTOMATION: 'true', PATH: scratch + delimiter + process.env.PATH }
  const port = 4455
  const driver = spawn('WebKitWebDriver', [`--port=${port}`], { env, stdio: 'ignore' })
  const call = async (path, body) => {
    const res = await fetch(`http://127.0.0.1:${port}${path}`, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    const { value } = await res.json()
    if (value?.error) throw new Error(`${value.error}: ${value.message}`)
    return value
  }
  const { sessionId } = await until('the app to start', () =>
    call('/session', { capabilities: { alwaysMatch: { 'webkitgtk:browserOptions': { binary: app, args: [] } } } }), 60)
  const xdotool = (...args) => execFileSync('xdotool', args, { encoding: 'utf8' }).trim()
  const visible = (title) => {
    try {
      return !!xdotool('search', '--onlyvisible', '--name', `^${title}$`)
    } catch {
      return false
    }
  }
  const running = () => {
    try {
      return !!execFileSync('pgrep', ['-x', 'harbour-desktop'])
    } catch {
      return false
    }
  }
  return {
    main: async (code) => {
      const value = await call(`/session/${sessionId}/execute/async`, {
        script: `const done = arguments[0]; (async () => { ${code} })().then((v) => done({ v }), (e) => done({ e: String(e) }))`,
        args: [],
      })
      if (value.e) throw new Error(value.e)
      return value.v
    },
    click: async (selector) => {
      const element = await call(`/session/${sessionId}/element`, { using: 'css selector', value: selector })
      await call(`/session/${sessionId}/element/${Object.values(element)[0]}/click`, {})
    },
    shot: async (name) =>
      shots && writeFileSync(join(shots, `${name}.png`), Buffer.from(await call(`/session/${sessionId}/screenshot`), 'base64')),
    visible,
    open: (link) => execFileSync(app, [link], { env }),
    async writeNote(text) {
      await sleep(2500)
      xdotool('type', '--delay', '20', text)
      if (shots) execFileSync('import', ['-window', 'root', join(shots, 'quick-note.png')])
      xdotool('key', 'ctrl+Return')
    },
    escape: () => xdotool('key', 'Escape'),
    pressShortcut: () => xdotool('key', 'ctrl+alt+n'),
    openedOutside: (address) => existsSync(opened) && readFileSync(opened, 'utf8').includes(address),
    close: () => xdotool('search', '--onlyvisible', '--name', '^Harbour$', 'windowclose'),
    running,
    stop: () => {
      driver.kill()
      if (running()) execFileSync('pkill', ['-x', 'harbour-desktop'])
    },
  }
}

const TYPE = `const type = (selector, text) => { const box = document.querySelector(selector); box.focus(); box.select(); document.execCommand('insertText', false, text) };`
const w = await (WINDOWS ? windows() : linux())
try {
  await step('asks for the server on first launch', async () => {
    await until('the address box', () => w.main(`return !document.getElementById('setup').hidden`))
    await w.shot('first-launch')
    assert.ok(w.visible('Harbour'))
  })

  await step('refuses what is not an address', async () => {
    await w.main(`${TYPE} type('#address', 'my server'); document.querySelector('#setup .primary').click()`)
    await until('the reason', () => w.main(`return document.getElementById('error').textContent.includes('web address')`))
  })

  await step('says when nothing answers, and offers another address', async () => {
    await w.main(`${TYPE} type('#address', 'localhost:8999'); setTimeout(() => document.querySelector('#setup .primary').click())`)
    await until('the message', () => w.main(`return !document.getElementById('unreachable').hidden`))
    await w.shot('unreachable')
    await w.main(`document.getElementById('change').click()`)
  })

  await step('opens the server and signs in', async () => {
    await w.main(`${TYPE} type('#address', '${server.replace('http://', '')}'); setTimeout(() => document.querySelector('#setup .primary').click())`)
    await until('the sign-in page', () => w.main(`return !!document.querySelector('input[type=password], input[placeholder*="oken"]')`))
    await w.main(`${TYPE} type('input[type=password], input[placeholder*="oken"]', '${token}'); [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Unlock')).click()`)
    await until('Home', () => w.main(`return !document.querySelector('input[placeholder*="oken"]') && !!document.querySelector('nav, aside')`))
    // A new library opens with the welcome over it.
    await w.main(`[...document.querySelectorAll('button')].find((b) => b.textContent === 'Skip')?.click()`)
    await sleep(1500)
    await w.shot('home')
  })

  await step('the page knows the app, and cannot reach past it', async () => {
    assert.match(await w.main('return window.harbourDesktop.version'), /^\d/)
    const refused = `return window.__TAURI_INTERNALS__.invoke('connect', { address: 'https://example.com' }).then(() => 'allowed', (e) => String(e))`
    assert.match(await w.main(refused), /not allowed|denied|not found/i)
  })

  await step('records from the microphone', async () => {
    // With Quick add, noting how much sound it sends the server.
    await w.main(`
      window.sent = 0
      const send = window.fetch
      window.fetch = (to, what) => {
        if (String(to.url ?? to).includes('/api/voice/listen')) window.sent += what.body.get('file')?.size ?? 0
        return send(to, what)
      }
      dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyR', key: 'r', altKey: true, bubbles: true }))`)
    await until('a few seconds of sound', () => w.main('return window.sent > 20000'))
    await w.shot('speak')
    await w.main(`dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); location.reload()`)
    await sleep(2000)
    await until('Home', () => w.main(`return !!document.querySelector('nav, aside')`))
  })

  await step('saves downloads, without replacing any', async () => {
    const name = `harbour-try-${process.pid}`
    const save = `const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['hello'])); a.download = '${name}.txt'; document.body.append(a); a.click(); a.remove()`
    const mine = () => readdirSync(downloads).filter((f) => f.startsWith(name)).sort()
    await w.main(save)
    await until('the first', () => mine().length === 1)
    await w.main(save)
    await until('the second', () => mine().length === 2)
    assert.deepEqual(mine(), [`${name} (1).txt`, `${name}.txt`])
    await until('its text', () => readFileSync(join(downloads, `${name}.txt`), 'utf8') === 'hello')
    mine().forEach((f) => rmSync(join(downloads, f)))
    // One the server sends, rather than one the page made.
    const before = readdirSync(downloads)
    await w.main(`location.assign('/api/export')`)
    const zip = await until('the export', () => readdirSync(downloads).find((f) => !before.includes(f) && f.endsWith('.zip')))
    await until('all of it', () => readFileSync(join(downloads, zip)).subarray(0, 2).toString() === 'PK')
    rmSync(join(downloads, zip))
  })

  await step('opens other sites in the browser, and videos in the page', async () => {
    // Another site, which knows when a browser asks for its pages: one that's already open doesn't show in its command.
    const asked = []
    const other = createServer((req, res) => (asked.push(req.url), res.end('Another site')))
    await new Promise((ready) => other.listen(0, '127.0.0.1', ready))
    const site = `127.0.0.1:${other.address().port}`
    const outside = (page) => asked.includes(page) || w.openedOutside(site + page)
    const here = await w.main('return location.href')
    await w.main(`location.href = 'http://${site}/link'`)
    await until('the link', () => outside('/link'))
    // Pressed for real, as web views ignore new windows that nobody asked for.
    await w.main(`const a = document.createElement('a'); a.id = 'try'; a.textContent = 'Try'; a.href = 'http://${site}/window'; a.target = '_blank'
      a.style.cssText = 'position:fixed;top:0;left:0;z-index:9999;background:white;padding:20px'; document.body.append(a)`)
    await w.click('#try')
    await until('the new window', () => outside('/window'))
    await w.main(`document.getElementById('try').remove()`)
    await w.main(`const f = document.createElement('iframe'); f.src = 'https://www.youtube-nocookie.com/embed/harbour-video'; document.body.append(f); setTimeout(() => f.remove(), 2500)`)
    await sleep(2000)
    assert.ok(!w.openedOutside('harbour-video'), 'the video opened in the browser')
    assert.equal(await w.main('return location.href'), here)
    other.close()
    other.closeAllConnections()
  })

  await step('takes a quick note from anywhere', async () => {
    const text = `A quick note from ${process.platform}`
    w.open('recall://capture')
    await until('the window', () => w.visible('Quick note'))
    await w.writeNote(text)
    await until('the note', async () => JSON.stringify(await api('/api/items')).includes(text))
    await until('the window to go', () => !w.visible('Quick note'))
    w.pressShortcut()
    await until('the shortcut to open it again', () => w.visible('Quick note'))
    await sleep(1000)
    await w.escape()
    await until('Escape to close it', () => !w.visible('Quick note'))
  })

  await step('searches from a link', async () => {
    w.open('recall://search?q=quick')
    await until('the search', () => w.main(`return new URLSearchParams(location.search).get('q') === 'quick'`))
    await sleep(1500)
    await w.shot('search')
  })

  await step('Settings can change the server', async () => {
    await w.main(`setTimeout(() => window.harbourDesktop.send('server'))`)
    await until('the address box', () => w.main(`return document.getElementById('address')?.value === '${server}'`))
    await w.main(`setTimeout(() => document.getElementById('cancel').click())`)
    await until('Harbour again', () => w.main(`return !!document.getElementById('root')`))
  })

  await step('closing it does what it should', async () => {
    w.close()
    if (WINDOWS) {
      await until('it to hide', () => !w.visible('Harbour'))
      assert.ok(w.running())
      w.open('recall://open')
      await until('it to come back', () => w.visible('Harbour'))
    } else {
      // Nothing shows tray icons where this runs, so it goes.
      await until('it to stop', () => !w.running())
    }
  })
  console.log('All of it works.')
} catch (e) {
  await w.shot('failed').catch(() => {})
  console.error(e)
  process.exitCode = 1
} finally {
  w.stop()
  rmSync(scratch, { recursive: true, force: true })
}
process.exit()
