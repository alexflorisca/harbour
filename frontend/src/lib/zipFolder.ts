// Puts a chosen folder into a zip, so a whole Obsidian vault or a folder of Markdown can be sent as one file without
// the person zipping it. Nothing is compressed: the zip points at the files on the disk, so a large vault isn't held
// in memory.

const LIMIT = 0xffffffff
const MOST_FILES = 65000

let table: Uint32Array | null = null

function crc32(data: Uint8Array) {
  table ??= Uint32Array.from({ length: 256 }, (_, n) => {
    for (let i = 0; i < 8; i++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1
    return n
  })
  let crc = LIMIT
  for (let i = 0; i < data.length; i++) crc = table[(crc ^ data[i]) & 0xff] ^ (crc >>> 8)
  return (crc ^ LIMIT) >>> 0
}

/** Little-endian numbers as [bytes, value] pairs. */
function bytes(...fields: [2 | 4, number][]) {
  const out = new DataView(new ArrayBuffer(fields.reduce((n, [size]) => n + size, 0)))
  let at = 0
  for (const [size, value] of fields) {
    if (size === 2) out.setUint16(at, value, true)
    else out.setUint32(at, value, true)
    at += size
  }
  return new Uint8Array(out.buffer)
}

/** Files in hidden folders (.obsidian, .git, .trash) or hidden themselves, which are never notes. */
const hidden = (path: string) => path.split('/').some((part) => part.startsWith('.'))

export const folderName = (files: File[]) => files[0]?.webkitRelativePath.split('/')[0] || 'Folder'

/** The files of a folder picked with `<input webkitdirectory>` as one zip, with their paths and dates. `rename` puts
 * them in a folder of another name. */
export async function zipFolder(files: File[], rename?: string): Promise<File> {
  const name = rename ?? folderName(files)
  const chosen = files.filter((f) => !hidden(f.webkitRelativePath))
  if (!chosen.length) throw new Error('There is nothing in this folder to bring in.')
  if (chosen.length > MOST_FILES || chosen.reduce((n, f) => n + f.size, 0) > LIMIT * 0.98)
    throw new Error('This folder is too large to send at once. Choose the folders inside it one at a time.')
  const parts: BlobPart[] = []
  const directory: BlobPart[] = []
  let at = 0
  let directorySize = 0
  for (const file of chosen) {
    const path = new TextEncoder().encode([name, ...file.webkitRelativePath.split('/').slice(1)].join('/'))
    const crc = crc32(new Uint8Array(await file.arrayBuffer()))
    // When the file was last changed, in seconds, in the field zips keep the exact time in.
    const time = bytes([2, 0x5455], [2, 5])
    const changed = new Uint8Array([1, ...bytes([4, Math.floor(file.lastModified / 1000) >>> 0])])
    const about: [2 | 4, number][] = [
      [2, 20], // the version of zip needed
      [2, 0x800], // names are UTF-8
      [2, 0], // not compressed
      [2, 0],
      [2, 0x21], // 1 January 1980, for what reads only this
      [4, crc],
      [4, file.size],
      [4, file.size],
      [2, path.length],
      [2, 9],
    ]
    const local = bytes([4, 0x04034b50], ...about)
    parts.push(local, path, time, changed, file)
    const central = bytes([4, 0x02014b50], [2, 20], ...about, [2, 0], [2, 0], [2, 0], [4, 0], [4, at])
    directory.push(central, path, time, changed)
    at += local.length + path.length + 9 + file.size
    directorySize += central.length + path.length + 9
  }
  const end = bytes([4, 0x06054b50], [2, 0], [2, 0], [2, chosen.length], [2, chosen.length], [4, directorySize], [4, at], [2, 0])
  return new File([...parts, ...directory, end], `${name}.zip`, { type: 'application/zip' })
}

/** Whether this browser can choose a folder. Phones say they can and then can't. */
export const canChooseFolder = () =>
  'webkitdirectory' in HTMLInputElement.prototype && window.matchMedia('(pointer: fine)').matches
