const input = document.getElementById('server')
const status = document.getElementById('status')

const say = (text, error = false) => {
  status.textContent = text
  status.className = error ? 'error' : ''
}

chrome.storage.sync.get('server').then(({ server }) => {
  if (server) input.value = server
})

chrome.commands.getAll().then((commands) => {
  const key = commands.find((c) => c.name === '_execute_action')?.shortcut
  document.getElementById('shortcut').textContent = key || 'no shortcut set'
})

document.getElementById('shortcuts').addEventListener('click', (e) => {
  e.preventDefault()
  chrome.tabs.create({ url: 'chrome://extensions/shortcuts' })
})

document.getElementById('form').addEventListener('submit', async (e) => {
  e.preventDefault()
  let origin
  try {
    origin = new URL(input.value.trim()).origin
  } catch {
    return say('That isn’t a web address.', true)
  }
  if (!/^https?:/.test(origin)) return say('The address should start with https://', true)
  // Chrome asks once to let the extension open Harbour's clip window and hand it the page.
  const allowed = await chrome.permissions.request({ origins: [origin + '/*'] })
  if (!allowed) return say('Chrome needs your OK to open Harbour from the extension.', true)
  await chrome.storage.sync.set({ server: origin })
  input.value = origin
  say('Saved. Click the Harbour button on any page to save it.')
})
