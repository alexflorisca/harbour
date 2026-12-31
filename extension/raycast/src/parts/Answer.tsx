/** An answer from the library, written as it arrives, with what it was read from. */
import { Action, ActionPanel, Detail, Form, Icon, showHUD, useNavigation, Keyboard } from '@raycast/api'
import { useEffect, useRef, useState } from 'react'
import { answer, api, during, itemPage, openPage, pageUrl, say, type Turn } from '../lib/harbour'
import type { AskSource, Plan } from '../lib/types'
import { answerShown, plainly, shorten } from '../lib/words'
import { Review } from './Review'

const sourcePage = (s: AskSource) => (s.source === 'record' ? (s.link?.startsWith('/') ? s.link : '/home') : itemPage(s.id))

export function Answer({ question, history = [] }: { question: string; history?: Turn[] }) {
  const { push } = useNavigation()
  const [text, setText] = useState('')
  const [doing, setDoing] = useState('Looking through your Harbour')
  const [sources, setSources] = useState<AskSource[]>([])
  const [cited, setCited] = useState<number[]>([])
  const [toAdd, setToAdd] = useState<Plan | null>(null)
  const [problem, setProblem] = useState('')
  const [finished, setFinished] = useState(false)
  // What was asked before is as it was when this opened.
  const before = useRef(history)

  useEffect(() => {
    const stop = new AbortController()
    void (async () => {
      try {
        for await (const e of answer(question, before.current, stop.signal)) {
          if (e.type === 'text') setText((t) => t + e.data)
          else if (e.type === 'sources') {
            setSources(e.data)
            setDoing('Reading what was found')
          } else if (e.type === 'done') setCited(e.data.cited)
          else if (e.type === 'actions') setToAdd(e.data)
          else if (e.type === 'error') setProblem(e.data.message)
        }
      } catch (e) {
        if (!stop.signal.aborted) {
          setProblem(e instanceof Error ? e.message : String(e))
          await say(e, 'Couldn’t answer that')
        }
      } finally {
        if (!stop.signal.aborted) setFinished(true)
      }
    })()
    return () => stop.abort()
  }, [question])

  const shown = sources.filter((s) => cited.includes(s.n))
  const body = toAdd
    ? 'That’s something to add rather than a question. Press return to check it before it’s saved.'
    : answerShown(text, sources, (s) => pageUrl(sourcePage(s))) + (problem ? `\n\n*${plainly(problem)}*` : '') ||
      (finished ? '*No answer came back.*' : `*${doing}…*`)

  return (
    <Detail
      isLoading={!finished}
      navigationTitle={shorten(question, 60)}
      markdown={`### ${plainly(question)}\n\n${body}`}
      metadata={
        shown.length ? (
          <Detail.Metadata>
            {shown.map((s) => (
              <Detail.Metadata.Link key={s.n} title={`${s.n}`} text={shorten(s.title || 'Untitled', 40)} target={pageUrl(sourcePage(s))} />
            ))}
          </Detail.Metadata>
        ) : undefined
      }
      actions={
        <ActionPanel>
          {toAdd && (
            <Action title="Check and Save" icon={Icon.CheckCircle} onAction={() => push(<Review plan={toAdd} said={question} />)} />
          )}
          {!toAdd && finished && (
            <Action.Push
              title="Ask More"
              icon={Icon.SpeechBubble}
              target={
                <AskForm
                  history={[...before.current, { role: 'user', content: question }, { role: 'assistant', content: text || problem }]}
                />
              }
            />
          )}
          {text && <Action.CopyToClipboard title="Copy Answer" content={text.replace(/\s?\[\d+\]/g, '')} />}
          {text && finished && (
            <Action
              title="Keep as Note"
              icon={Icon.Document}
              shortcut={Keyboard.Shortcut.Common.Save}
              onAction={() =>
                void during('Saving', 'Kept as a note', () =>
                  api.addNote({
                    title: question,
                    markdown: text.replace(/\s?\[\d+\]/g, ''),
                    answer: true,
                  }),
                )
              }
            />
          )}
          {shown.length > 0 && (
            <ActionPanel.Submenu title="Open Source" icon={Icon.Link} shortcut={Keyboard.Shortcut.Common.Open}>
              {shown.map((s) => (
                <Action
                  key={s.n}
                  title={`${s.n}. ${s.title || 'Untitled'}`}
                  onAction={() => void openPage(sourcePage(s)).catch((e) => showHUD(String(e)))}
                />
              ))}
            </ActionPanel.Submenu>
          )}
        </ActionPanel>
      }
    />
  )
}

export function AskForm({ history = [] }: { history?: Turn[] }) {
  const { push } = useNavigation()
  return (
    <Form
      navigationTitle={history.length ? 'Ask More' : 'Ask Harbour'}
      actions={
        <ActionPanel>
          <Action.SubmitForm
            title="Ask"
            icon={Icon.SpeechBubble}
            onSubmit={(v: { question: string }) => {
              if (v.question.trim()) push(<Answer question={v.question.trim()} history={history} />)
            }}
          />
        </ActionPanel>
      }
    >
      <Form.TextArea id="question" title="Question" placeholder="When is the boiler service due?" />
    </Form>
  )
}
