/** Reading an item without leaving Raycast, and what goes with it. */
import { Action, ActionPanel, Detail, Icon, List } from '@raycast/api'
import { useCachedPromise, usePromise } from '@raycast/utils'
import { api, itemPage } from '../lib/harbour'
import { noPictures, plainly } from '../lib/words'
import { Empty, ItemRow, OpenInHarbour } from './pieces'

export function NoteText({ id, title }: { id: string; title: string }) {
  const { data, error, isLoading } = usePromise(api.read, [id])
  const body = error ? plainly(error.message) : data ? noPictures(data.markdown) || '*Nothing is written here.*' : ''
  return (
    <Detail
      isLoading={isLoading}
      navigationTitle={title}
      markdown={`# ${plainly(title || 'Untitled')}\n\n${body}`}
      actions={
        <ActionPanel>
          <OpenInHarbour to={itemPage(id)} />
          {data && <Action.CopyToClipboard title="Copy Text" content={data.markdown} />}
          <Action.Push
            title="Show Related"
            icon={Icon.Link}
            shortcut={{ modifiers: ['cmd'], key: 'l' }}
            target={<RelatedItems id={id} title={title} />}
          />
        </ActionPanel>
      }
    />
  )
}

export function RelatedItems({ id, title }: { id: string; title: string }) {
  const { data, error, isLoading } = useCachedPromise(api.related, [id])
  return (
    <List isLoading={isLoading} navigationTitle={`Related to ${title || 'Untitled'}`}>
      <Empty error={error} loading={isLoading} icon={Icon.Link} title="Nothing Close to This Yet" />
      {data?.map((item) => (
        <ItemRow key={item.id} item={item} />
      ))}
    </List>
  )
}
