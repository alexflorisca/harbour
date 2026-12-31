import { useNavigate } from 'react-router-dom'
import { Depth } from '../components/Sheet'
import { closeOver, useOver } from '../lib/over'
import { useOverKinds } from './overKinds'

/** Everything open over the page, each on top of the one it was opened from. */
export function Overlays() {
  const navigate = useNavigate()
  const kinds = useOverKinds()
  return useOver().map((o, i) => {
    const View = kinds[o.kind]?.View
    return (
      View && (
        <Depth key={`${o.kind}:${o.id}`} value={i + 1}>
          <View id={o.id} account={o.account} onClose={() => closeOver(navigate, o)} />
        </Depth>
      )
    )
  })
}
