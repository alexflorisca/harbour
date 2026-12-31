// Saves the page you're on to Harbour. The page is read here and handed to Harbour's own clip window, which saves it
// with your Harbour sign-in, so the extension never holds a password or token.

importScripts('snapshot.js')

const MENU_PAGE = 'harbour-page'
const MENU_LINK = 'harbour-link'

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: MENU_PAGE, title: 'Save to Harbour', contexts: ['page', 'selection'] })
    chrome.contextMenus.create({ id: MENU_LINK, title: 'Save link to Harbour', contexts: ['link'] })
  })
  if (reason === 'install' && !(await server())) chrome.runtime.openOptionsPage()
})

chrome.action.onClicked.addListener((tab) => save(tab))

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === MENU_LINK && info.linkUrl) save(tab, { url: info.linkUrl, title: info.selectionText || '', selection: '' })
  else save(tab)
})

/** The Harbour address from the options page, as an origin, or null when it isn't set or allowed yet. */
async function server() {
  const { server } = await chrome.storage.sync.get('server')
  if (!server) return null
  let origin
  try {
    origin = new URL(server).origin
  } catch {
    return null
  }
  return (await chrome.permissions.contains({ origins: [origin + '/*'] })) ? origin : null
}

/** What the page shows: its address, title, selected text and HTML, so pages you're signed in to save as you see them. */
async function readPage(tab) {
  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => ({
        url: location.href,
        title: document.title,
        selection: String(getSelection()),
      }),
    })
    if (result) {
      // The page with its styles written in, so the article keeps its layout. A page that can't be read that way
      // still saves as its plain HTML.
      try {
        const [{ result: html }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: harbourSnapshot })
        result.html = html
      } catch {
        const [{ result: html }] = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          func: () => document.documentElement.outerHTML,
        })
        result.html = html
      }
      return result
    }
  } catch {
    // Chrome's own pages and the Web Store can't be read; Harbour will try to download the address instead.
  }
  return { url: tab.url || '', title: tab.title || '', selection: '' }
}

async function save(tab, given) {
  const origin = await server()
  if (!origin) {
    chrome.runtime.openOptionsPage()
    return
  }
  const page = given || (await readPage(tab))
  const win = await chrome.windows.create({
    url: origin + '/clip?from=extension',
    type: 'popup',
    width: 460,
    height: 620,
    focused: true,
  })
  const tabId = win.tabs[0].id
  await chrome.storage.session.set({ ['clip-' + tabId]: { origin, page } })
  const opened = await chrome.tabs.get(tabId)
  if (opened.status === 'complete') deliver(opened)
}

// Hands the page over each time the clip window finishes loading (again after signing in, say) until it is saved.
chrome.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.status === 'complete') deliver(tab)
})

async function deliver(tab) {
  const tabId = tab.id
  const key = 'clip-' + tabId
  const pending = (await chrome.storage.session.get(key))[key]
  if (!pending || !tab.url) return
  const at = new URL(tab.url)
  if (at.origin !== pending.origin || at.pathname !== '/clip') return
  await chrome.scripting.executeScript({
    target: { tabId },
    world: 'MAIN',
    func: (page) => {
      window.harbourExtensionPage = page
      window.dispatchEvent(new Event('harbour-extension-page'))
    },
    args: [pending.page],
  })
  await chrome.scripting.executeScript({
    target: { tabId },
    func: () => window.addEventListener('harbour-clip-saved', () => chrome.runtime.sendMessage('harbour-clip-saved'), { once: true }),
  })
}

// Harbour says it saved: show the tick for a moment, then close the window.
chrome.runtime.onMessage.addListener((message, sender) => {
  if (message !== 'harbour-clip-saved' || !sender.tab) return
  const { id, windowId } = sender.tab
  chrome.storage.session.remove('clip-' + id)
  setTimeout(() => chrome.windows.remove(windowId).catch(() => {}), 1500)
})

chrome.tabs.onRemoved.addListener((tabId) => chrome.storage.session.remove('clip-' + tabId))
