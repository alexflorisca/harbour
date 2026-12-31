import { describe, expect, it } from 'vitest'
import { driveFileUrl, driveLink, driveParts, googleFileUrl, hasDriveLink, insideDrive } from './driveLinks'

const ID = '1AbC_dEf-GhIjKlMnOpQrStUvWxYz0123456789'

describe('driveLink', () => {
  it.each([
    [`https://docs.google.com/document/d/${ID}/edit?usp=sharing#heading=h.x`, ID, 'Google Doc'],
    [`https://docs.google.com/document/u/1/d/${ID}/edit`, ID, 'Google Doc'],
    [`https://docs.google.com/a/work.example/spreadsheets/d/${ID}`, ID, 'Google Sheet'],
    [`https://drive.google.com/file/d/${ID}/view`, ID, 'Drive file'],
    [`https://drive.google.com/open?id=${ID}`, ID, 'Drive file'],
    [`https://drive.google.com/drive/u/0/folders/${ID}?resourcekey=0`, ID, 'Drive folder'],
    [`https://docs.google.com/forms/d/e/${ID}/viewform`, null, 'Google Form'],
  ])('%s', (url, id, kind) => expect(driveLink(url)).toEqual({ url, id, kind }))

  it.each([
    'https://drive.google.com/drive/my-drive',
    `https://docs.google.com.evil.example/document/d/${ID}`,
    `javascript://docs.google.com/document/d/${ID}/%0aalert(1)`,
    'not a link',
  ])('leaves %s alone', (url) => expect(driveLink(url)).toBeNull())
})

it('cuts a text around its links, leaving the punctuation after one', () => {
  const url = `https://docs.google.com/document/d/${ID}/edit`
  expect(driveParts(`Read ${url}, then call (${url}).`).map((p) => (typeof p === 'string' ? p : p.id))).toEqual([
    'Read ',
    ID,
    ', then call (',
    ID,
    ').',
  ])
  expect(driveParts('Read https://example.com/a')).toEqual(['Read https://example.com/a'])
  expect(hasDriveLink('My https://drive.google.com/drive/my-drive')).toBe(false)
})

it('opens files and folders inside Harbour, and leaves Google’s own files to Google', () => {
  for (const kind of ['document', 'spreadsheets', 'presentation']) {
    expect(insideDrive(`https://docs.google.com/${kind}/d/${ID}/edit`)).toBeNull()
  }
  expect(insideDrive(driveFileUrl(ID))).toEqual({ file: ID })
  expect(insideDrive(`https://drive.google.com/drive/folders/${ID}`)).toEqual({ folder: ID })
  expect(insideDrive(`https://docs.google.com/forms/d/${ID}/edit`)).toBeNull()
  expect(insideDrive('https://drive.google.com/drive/my-drive')).toBeNull()
  expect(insideDrive('https://example.com/file/d/1/view')).toBeNull()
})

it('knows where Google opens its own files', () => {
  const url = (kind: string) => googleFileUrl({ id: ID, mime: `application/vnd.google-apps.${kind}` })
  expect(url('document')).toBe(`https://docs.google.com/document/d/${ID}/edit`)
  expect(url('spreadsheet')).toBe(`https://docs.google.com/spreadsheets/d/${ID}/edit`)
  expect(url('presentation')).toBe(`https://docs.google.com/presentation/d/${ID}/edit`)
  expect(url('drawing')).toBeNull()
  expect(googleFileUrl({ id: ID, mime: 'application/pdf' })).toBeNull()
})
