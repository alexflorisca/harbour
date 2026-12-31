import { Action, ActionPanel, Detail, Form, Icon, type LaunchProps, useNavigation } from '@raycast/api'
import { usePromise } from '@raycast/utils'
import { useState } from 'react'
import { api, say } from './lib/harbour'
import { plainly } from './lib/words'
import { Answer } from './parts/Answer'
import { Review } from './parts/Review'

const NOTHING = 'Couldn’t find anything to add or do in that. Try saying it another way.'

export default function QuickAdd({ arguments: given, fallbackText }: LaunchProps<{ arguments: Arguments.QuickAdd }>) {
  const said = (given.text || fallbackText || '').trim()
  return said ? <Read said={said} /> : <Write />
}

/** For words given with the command: straight to checking them. */
function Read({ said }: { said: string }) {
  const { data, error } = usePromise(api.plan, [said])
  if (data?.question) return <Answer question={said} />
  if (data?.actions.length) return <Review plan={data} said={said} />
  if (data || error) return <Write text={said} problem={error?.message ?? NOTHING} />
  return <Detail isLoading markdown={`### ${plainly(said)}\n\n*Working it out…*`} />
}

function Write({ text = '', problem = '' }: { text?: string; problem?: string }) {
  const { push } = useNavigation()
  const [thinking, setThinking] = useState(false)
  const [wrong, setWrong] = useState(problem)

  const read = async ({ text }: { text: string }) => {
    const said = text.trim()
    if (!said || thinking) return
    setThinking(true)
    try {
      const plan = await api.plan(said)
      if (plan.question) push(<Answer question={said} />)
      else if (plan.actions.length) push(<Review plan={plan} said={said} />)
      else setWrong(NOTHING)
    } catch (e) {
      await say(e, 'Couldn’t read that')
    } finally {
      setThinking(false)
    }
  }

  return (
    <Form
      isLoading={thinking}
      enableDrafts={!text}
      actions={
        <ActionPanel>
          <Action.SubmitForm title="Go on" icon={Icon.ArrowRight} onSubmit={read} />
        </ActionPanel>
      }
    >
      <Form.TextArea
        id="text"
        title="What to Add or Do"
        defaultValue={text || undefined}
        placeholder="Add Space Jam to my films. Lunch with Sam on Friday at 1."
        error={wrong || undefined}
        onChange={() => setWrong('')}
      />
      <Form.Description text="In your own words. You check it before anything is saved." />
    </Form>
  )
}
