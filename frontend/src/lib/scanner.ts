import { DocumentScanner } from '@capacitor-mlkit/document-scanner'
import { App } from '@capacitor/app'
import { Capacitor, registerPlugin } from '@capacitor/core'
import { Filesystem } from '@capacitor/filesystem'
import { format } from 'date-fns'

/** Apple's document scanner, in the iPhone app (DocumentCameraPlugin.swift). */
const DocumentCamera = registerPlugin<{ scan(): Promise<{ pdf?: string }> }>('DocumentCamera')
const apple = Capacitor.isPluginAvailable('DocumentCamera')

export const canScan = apple || Capacitor.getPlatform() === 'android'

interface ScanResult {
  pdf?: { uri: string; pageCount: number }
}

async function toFile(result: ScanResult): Promise<File | null> {
  if (!result.pdf) return null
  return scanFile((await Filesystem.readFile({ path: result.pdf.uri })).data)
}

async function scanFile(data: string | Blob): Promise<File> {
  const blob = typeof data === 'string' ? await (await fetch(`data:application/pdf;base64,${data}`)).blob() : data
  // A generic name lets the server give the scan a descriptive title from its text.
  return new File([blob], `Scan ${format(new Date(), 'yyyy-MM-dd HH.mm')}.pdf`, { type: 'application/pdf' })
}

/** Opens the phone's document scanner, Google's or Apple's, and returns the scan as a PDF, or null if the user cancelled. */
export async function scanDocument(): Promise<File | null> {
  if (apple) {
    const { pdf } = await DocumentCamera.scan()
    return pdf ? scanFile(pdf) : null
  }
  try {
    const result = await DocumentScanner.scanDocument({ resultFormats: 'PDF', pageLimit: 50, galleryImportAllowed: true })
    return await toFile(result)
  } catch (e) {
    // Android's RESULT_CANCELED is 0.
    if (/Result code: 0$/.test((e as Error).message)) return null
    throw e
  }
}

/**
 * Android can kill the app while the scanner is open; the scan then arrives after a restart
 * instead of resolving scanDocument's promise.
 */
export async function onRestoredScan(handle: (file: File) => void): Promise<() => void> {
  const listener = await App.addListener('appRestoredResult', async (event) => {
    if (event.pluginId !== 'DocumentScanner' || !event.success) return
    const file = await toFile(event.data as ScanResult)
    if (file) handle(file)
  })
  return () => listener.remove()
}

/** Marks a scan taken for tasks, so one that arrives after Android restarts the app is read for tasks too. */
export const SCAN_FOR_TASKS = 'scan:for-tasks'

/** A photo or scan of a page: the document scanner in the phone apps, else the file picker (which offers the camera
 * on phones). Resolves null if the person cancels. */
export async function pickPage(): Promise<File | null> {
  if (canScan) {
    localStorage.setItem(SCAN_FOR_TASKS, '1')
    try {
      return await scanDocument()
    } finally {
      localStorage.removeItem(SCAN_FOR_TASKS)
    }
  }
  return new Promise((resolve) => {
    const input = document.createElement('input')
    input.type = 'file'
    input.accept = 'image/*,application/pdf'
    input.onchange = () => resolve(input.files?.[0] ?? null)
    input.oncancel = () => resolve(null)
    input.click()
  })
}
