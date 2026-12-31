import { useCallback, useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { canScan, onRestoredScan, pickPage, SCAN_FOR_TASKS, scanDocument } from '../lib/scanner'

/** Scanning a page into a note, or a handwritten list into tasks. */
export function useScanning(upload: (files: File[], scanned?: boolean) => Promise<boolean>, canScanTasks: boolean) {
  const [scanning, setScanning] = useState(false)
  // A photo or scan of a handwritten list, being read into tasks.
  const [taskScan, setTaskScan] = useState<File | null>(null)
  const scanTasks = useMemo(
    () =>
      canScanTasks
        ? async () => {
            try {
              const file = await pickPage()
              if (file) setTaskScan(file)
            } catch (e) {
              toast.error('Couldn’t scan', { description: (e as Error).message })
            }
          }
        : undefined,
    [canScanTasks],
  )
  const scan = useCallback(async () => {
    setScanning(true)
    try {
      const file = await scanDocument()
      if (file) await upload([file], true)
    } catch (e) {
      toast.error('Couldn’t scan', { description: (e as Error).message })
    } finally {
      setScanning(false)
    }
  }, [upload])

  useEffect(() => {
    if (!canScan) return
    const stop = onRestoredScan((file) => {
      if (localStorage.getItem(SCAN_FOR_TASKS)) {
        localStorage.removeItem(SCAN_FOR_TASKS)
        setTaskScan(file)
      } else upload([file], true)
    })
    return () => {
      stop.then((remove) => remove())
    }
  }, [upload])

  return { scan, scanning, scanTasks, taskScan, closeTaskScan: () => setTaskScan(null) }
}
