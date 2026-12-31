import { expect, test } from 'vitest'
import { zipFolder } from './zipFolder'

const file = (path: string, text: string, lastModified = 0) => {
  const f = new File([text], path.split('/').pop()!, { lastModified })
  Object.defineProperty(f, 'webkitRelativePath', { value: path })
  return f
}

/** Each file a zip's directory lists: its name, its text, and the checksum and date given for it. */
async function read(zip: File) {
  const data = new Uint8Array(await zip.arrayBuffer())
  const view = new DataView(data.buffer)
  const text = (from: number, n: number) => new TextDecoder().decode(data.subarray(from, from + n))
  const end = data.length - 22
  expect(view.getUint32(end, true)).toBe(0x06054b50)
  let at = view.getUint32(end + 16, true)
  return Array.from({ length: view.getUint16(end + 10, true) }, () => {
    expect(view.getUint32(at, true)).toBe(0x02014b50)
    const [crc, size] = [view.getUint32(at + 16, true), view.getUint32(at + 24, true)]
    const [name, extra] = [view.getUint16(at + 28, true), view.getUint16(at + 30, true)]
    const local = view.getUint32(at + 42, true)
    expect(view.getUint32(local, true)).toBe(0x04034b50)
    const body = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true)
    const found = { name: text(at + 46, name), text: text(body, size), crc, changed: view.getUint32(at + 46 + name + 5, true) }
    at += 46 + name + extra
    return found
  })
}

test('a chosen folder becomes a zip, with its dates and without its hidden files', async () => {
  const zip = await zipFolder(
    [file('Vault/Café/One.md', 'héllo', 1_600_000_000_000), file('Vault/.obsidian/app.json', '{}'), file('Vault/empty.md', '')],
    'My notes',
  )
  expect(zip.name).toBe('My notes.zip')
  expect(await read(zip)).toEqual([
    { name: 'My notes/Café/One.md', text: 'héllo', crc: 2654700086, changed: 1_600_000_000 },
    { name: 'My notes/empty.md', text: '', crc: 0, changed: 0 },
  ])
})

test('a folder of only hidden files says there is nothing in it', async () => {
  await expect(zipFolder([file('Vault/.git/config', 'x')])).rejects.toThrow('nothing in this folder')
})
