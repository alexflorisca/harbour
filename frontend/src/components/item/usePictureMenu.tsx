import { Copy, Download } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { saveFile, savedFrom } from '../../lib/saveFile'
import PopMenu, { PopMenuItem } from '../PopMenu'

const HOLD_MS = 500
/** How far a held finger may drift, in pixels, before it's a scroll. */
const SLOP = 10

/** Copies a picture as a PNG, the one kind every browser can copy. */
async function copyPicture(img: HTMLImageElement) {
  const canvas = document.createElement('canvas')
  canvas.width = img.naturalWidth
  canvas.height = img.naturalHeight
  canvas.getContext('2d')!.drawImage(img, 0, 0)
  const png = new Promise<Blob>((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('It couldn’t be read')))))
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })])
}

/** Saving a picture, or the PDF a page belongs to, by right-clicking it or holding a finger on it. Put `handlers`
 * around the pictures and render `menu`. A picture that isn't kept in Harbour gets the browser's own menu. */
export function usePictureMenu() {
  const [on, setOn] = useState<{ img: HTMLImageElement; url: string; pdf: boolean; x: number; y: number } | null>(null)
  const close = useCallback(() => setOn(null), [])

  const hold = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number } | null>(null)
  const opened = useRef(false)
  const letGo = () => {
    clearTimeout(hold.current?.timer)
    hold.current = null
  }
  useEffect(() => letGo, [])

  /** The picture an event is on and what saving it saves, or null. */
  const pictureAt = (e: Event) => {
    // A clipped page's pictures are in a shadow root, which hides them from `target`.
    const img = e.composedPath()[0]
    const saved = img instanceof HTMLImageElement ? savedFrom(img.src) : null
    return saved && { img: img as HTMLImageElement, ...saved }
  }

  const handlers = {
    onContextMenu: (e: React.MouseEvent) => {
      const picture = pictureAt(e.nativeEvent)
      if (!picture) return
      e.preventDefault()
      letGo()
      opened.current = true
      setOn({ ...picture, x: e.clientX, y: e.clientY })
    },
    // Not every phone's web view turns a held finger into a right-click.
    onTouchStart: (e: React.TouchEvent) => {
      letGo()
      opened.current = false
      const picture = e.touches.length === 1 && pictureAt(e.nativeEvent)
      if (!picture) return
      const { clientX: x, clientY: y } = e.touches[0]
      const timer = setTimeout(() => {
        opened.current = true
        setOn({ ...picture, x, y })
      }, HOLD_MS)
      hold.current = { timer, x, y }
    },
    onTouchMove: (e: React.TouchEvent) => {
      const { clientX, clientY } = e.touches[0]
      if (hold.current && Math.hypot(clientX - hold.current.x, clientY - hold.current.y) > SLOP) letGo()
    },
    onTouchEnd: (e: React.TouchEvent) => {
      letGo()
      // Lifting the finger that opened the menu isn't a tap, which would close it again.
      if (opened.current) e.preventDefault()
      opened.current = false
    },
    onTouchCancel: letGo,
  }

  const menu = on && (
    <PopMenu label={on.pdf ? 'PDF' : 'Picture'} anchor={on.img} point={on} onClose={close}>
      <PopMenuItem icon={<Download size={15} />} onClick={() => (close(), saveFile(on.url))}>
        {on.pdf ? 'Save PDF' : 'Save picture'}
      </PopMenuItem>
      {!on.pdf && 'ClipboardItem' in window && (
        <PopMenuItem
          icon={<Copy size={15} />}
          onClick={() => {
            close()
            copyPicture(on.img).then(
              () => toast.success('Copied'),
              (e: Error) => toast.error('Couldn’t copy the picture', { description: e.message }),
            )
          }}
        >
          Copy picture
        </PopMenuItem>
      )}
    </PopMenu>
  )
  return { handlers, menu }
}
