import { useGiveBack } from '@/lib/giveBack'
import { useKeepFocus } from '@/lib/keepFocus'
import { Check, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useClockOnBlack } from '@/lib/clock'
import { plural } from '@/lib/format'
import { newId } from '@/lib/newId'
import { useEscape } from '@/lib/useKeydown'

export const canUseCamera = typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia

interface Shot {
  id: string
  file: File
  url: string
}

/**
 * A camera that stays open: tap the shutter for each plant, then Done hands over every photo at once. A thumbnail
 * tapped in the strip is taken back out. `onUnavailable` runs when the camera can't be opened (no permission, an
 * older Android app), so the phone's own camera can be used instead.
 */
export default function Camera({ onDone, onUnavailable }: { onDone: (files: File[]) => void; onUnavailable: () => void }) {
  useClockOnBlack()
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const [ready, setReady] = useState(false)
  const [shots, setShots] = useState<Shot[]>([])
  const flash = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((t) => t.stop())
        stream.current = s
        if (video.current) {
          video.current.srcObject = s
          void video.current.play().then(() => setReady(true), () => setReady(true))
        }
      })
      .catch(() => !cancelled && onUnavailable())
    return () => {
      cancelled = true
      stream.current?.getTracks().forEach((t) => t.stop())
    }
    // Opened once; the callbacks it was given don't change what it does.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const close = (files: File[]) => {
    stream.current?.getTracks().forEach((t) => t.stop())
    shots.forEach((s) => URL.revokeObjectURL(s.url))
    onDone(files)
  }

  useEscape(() => close([]))

  const snap = () => {
    const v = video.current
    if (!v || !v.videoWidth) return
    const canvas = document.createElement('canvas')
    canvas.width = v.videoWidth
    canvas.height = v.videoHeight
    canvas.getContext('2d')?.drawImage(v, 0, 0)
    flash.current?.animate([{ opacity: 0.7 }, { opacity: 0 }], { duration: 320, easing: 'ease-out' })
    canvas.toBlob(
      (blob) => {
        if (!blob) return
        const file = new File([blob], `plant-${Date.now()}.jpg`, { type: 'image/jpeg' })
        setShots((s) => [...s, { id: newId(), file, url: URL.createObjectURL(blob) }])
      },
      'image/jpeg',
      0.88,
    )
  }

  const drop = (id: string) =>
    setShots((s) => {
      const gone = s.find((x) => x.id === id)
      if (gone) URL.revokeObjectURL(gone.url)
      return s.filter((x) => x.id !== id)
    })

  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useGiveBack(panel)
  useKeepFocus(panel)
  return (
    <div
      ref={setPanel}
      aria-modal
      className="fixed inset-0 z-50 flex animate-fade flex-col bg-black text-white"
      role="dialog"
      aria-label="Camera"
    >
      <div className="relative min-h-0 flex-1">
        <video ref={video} playsInline muted className="absolute inset-0 size-full object-cover" />
        <div ref={flash} className="pointer-events-none absolute inset-0 bg-white opacity-0" />
        <button
          onClick={() => close([])}
          aria-label="Close the camera"
          className="press absolute top-[calc(1rem+env(safe-area-inset-top))] left-[calc(1rem+env(safe-area-inset-left))] grid size-10 place-items-center rounded-full bg-black/40 backdrop-blur"
        >
          <X size={20} />
        </button>
        <p className="absolute inset-x-0 top-[calc(1.6rem+env(safe-area-inset-top))] text-center text-sm text-white/80">
          {shots.length ? plural(shots.length, 'plant') : 'One photo for each plant'}
        </p>
      </div>

      <div className="space-y-4 bg-black pt-4 pr-[calc(1rem+env(safe-area-inset-right))] pb-[calc(1.5rem+env(safe-area-inset-bottom))] pl-[calc(1rem+env(safe-area-inset-left))]">
        <div className="flex h-14 gap-2 overflow-x-auto">
          {shots.map((s) => (
            <button key={s.id} onClick={() => drop(s.id)} aria-label="Take this photo out" className="relative shrink-0 animate-pop">
              <img src={s.url} alt="" className="size-14 rounded-lg object-cover" />
              <span className="absolute -top-1 -right-1 grid size-4 place-items-center rounded-full bg-black/70">
                <X size={10} />
              </span>
            </button>
          ))}
        </div>
        <div className="grid grid-cols-3 items-center">
          <span />
          <button
            onClick={snap}
            disabled={!ready}
            aria-label="Snap"
            className="mx-auto grid size-[4.5rem] place-items-center rounded-full border-4 border-white/90 transition active:scale-90 disabled:opacity-40"
          >
            <span className="size-14 rounded-full bg-white" />
          </button>
          <button
            onClick={() => close(shots.map((s) => s.file))}
            disabled={!shots.length}
            className="press ml-auto inline-flex items-center gap-1.5 rounded-full bg-white px-4 py-2 text-sm font-medium text-black disabled:opacity-0"
          >
            <Check size={15} /> Done
          </button>
        </div>
      </div>
    </div>
  )
}
