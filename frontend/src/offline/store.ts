/** What the app keeps on the device: a small wrapper over IndexedDB. Without it (a private window, a full disk), the
 * app works as it would with nothing saved, so every call gives up quietly. */

export type StoreName = 'pages' | 'notes' | 'changes' | 'meta'

const NAMES: StoreName[] = ['pages', 'notes', 'changes', 'meta']
let opening: Promise<IDBDatabase | null> | undefined

function open(): Promise<IDBDatabase | null> {
  opening ??= new Promise((resolve) => {
    try {
      const req = indexedDB.open('harbour', 1)
      req.onupgradeneeded = () => NAMES.forEach((n) => req.result.createObjectStore(n))
      req.onsuccess = () => {
        // Another window is updating or deleting the database: let it, and open again when next needed.
        const drop = () => {
          req.result.close()
          opening = undefined
        }
        req.result.onversionchange = drop
        req.result.onclose = () => (opening = undefined)
        resolve(req.result)
      }
      req.onerror = () => resolve(null)
      req.onblocked = () => resolve(null)
    } catch {
      resolve(null)
    }
  })
  return opening
}

/** Runs `work` in one transaction and gives its request's result once everything is written, or null if it failed. */
async function run<T>(store: StoreName, mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T | null> {
  const db = await open()
  if (!db) return null
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(store, mode)
      const req = work(tx.objectStore(store))
      tx.oncomplete = () => resolve(req ? req.result : null)
      tx.onerror = tx.onabort = () => resolve(null)
    } catch {
      resolve(null)
    }
  })
}

export const readAll = async <T>(store: StoreName): Promise<T[]> => (await run<T[]>(store, 'readonly', (s) => s.getAll())) ?? []
export const read = async <T>(store: StoreName, key: string): Promise<T | null> =>
  (await run<T>(store, 'readonly', (s) => s.get(key))) ?? null
export const wipe = (store: StoreName) => run(store, 'readwrite', (s) => void s.clear())

/** Writes and removes several entries together. Says whether they were written. */
export async function write(store: StoreName, put: [string, unknown][], remove: string[] = []): Promise<boolean> {
  let started = false
  await run(store, 'readwrite', (s) => {
    for (const [key, value] of put) s.put(value, key)
    for (const key of remove) s.delete(key)
    const last = s.count()
    last.onsuccess = () => (started = true)
    return last
  })
  return started
}

const OWNER = 'harbour.saved-for'

/** Whose data is on the device. */
export const savedFor = () => localStorage.getItem(OWNER)
export const saveFor = (owner: string) => localStorage.setItem(OWNER, owner)
