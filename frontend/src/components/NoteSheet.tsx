import ItemView from './ItemView'
import Sheet from './Sheet'

/** A note over whatever led to it, to read and change as on its own page. */
export function OpenNote({ id, onClose }: { id: string; onClose: () => void }) {
  return (
    <Sheet label="Note" onClose={onClose} size="page" bare>
      <div className="min-h-0 flex-1">
        <ItemView id={id} onClose={onClose} />
      </div>
    </Sheet>
  )
}
