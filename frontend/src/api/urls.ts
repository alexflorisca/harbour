/** Addresses the browser fetches by itself, for links and pictures. */

import { BASE, query } from './client'

/** A Drive file streamed through Harbour; Google Docs, Sheets and Slides arrive as PDF. */
export const driveContentUrl = (driveId: string, download = false) =>
  `${BASE}/api/drive/files/${driveId}/content${download ? '?download=true' : ''}`
/** A path on Harbour's server as a full address, for links and pictures the browser fetches itself. */
export const serverUrl = (path: string) => `${BASE}${path}`
export const emailAttachmentUrl = (messageId: string, partId: string, download = false) =>
  `${BASE}/api/gmail/messages/${encodeURIComponent(messageId)}/attachments/${encodeURIComponent(partId)}${download ? '?download=true' : ''}`
/** Where a browser goes to sign in with Google, coming back to `back`. */
export const googleSignInUrl = (back = '/') => `${BASE}/api/auth/google${query({ back })}`
export const driveThumbUrl = (driveId: string) => `${BASE}/api/drive/files/${driveId}/thumbnail`
export const fileThumbUrl = (fileId: string) => `${BASE}/api/files/${fileId}/thumbnail`
/** A PDF page rendered as a JPEG, for clients that can't show PDFs inline. */
export const pageImageUrl = (fileId: string, page: number, width: number) => `${BASE}/api/files/${fileId}/pages/${page}?width=${width}`
/** A Drive file laid out as a PDF, for kinds a browser can't show, such as Word files. */
export const drivePdfUrl = (driveId: string) => `${BASE}/api/drive/files/${driveId}/pdf`
export const drivePageUrl = (driveId: string, version: string, page: number, width: number) =>
  `${BASE}/api/drive/files/${driveId}/pages/${page}?width=${width}&v=${version}`
/** Everything in Harbour as a zip, without the parts named. */
/** The Claude plugin, with this Harbour's address in it. */
export const claudePluginUrl = `${BASE}/api/claude/plugin`

export const exportUrl = (leaveOut: string[]) =>
  `${BASE}/api/export${leaveOut.length ? `?${new URLSearchParams(leaveOut.map((id) => ['leave_out', id]))}` : ''}`
