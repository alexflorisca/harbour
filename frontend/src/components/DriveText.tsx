// Text that may hold links to Google Drive files, with each link shown by its file's name. `TextLinks` makes them links.

import { hasDriveLink, useDriveNames } from '../lib/driveLinks'

/** The words alone, for a row or button that already opens something. */
export function DriveText({ text }: { text: string }) {
  return hasDriveLink(text) ? <Named text={text} /> : <>{text}</>
}

function Named({ text }: { text: string }) {
  return <>{useDriveNames([text]).named(text)}</>
}
