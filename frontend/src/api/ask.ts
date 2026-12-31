import { BASE, failure, json, send } from './client'
import type { AskEvent } from './types'

/** Ask a question about the user's items; yields server-sent events as they arrive. */
export async function* ask(
  question: string,
  history: { role: 'user' | 'assistant'; content: string }[],
  signal?: AbortSignal,
  /** Answer it even if it sounds like something to add. */
  answerOnly = false,
): AsyncGenerator<AskEvent> {
  const res = await send(BASE + '/api/ask', {
    credentials: 'include',
    signal,
    ...json('POST', { question, history, answer_only: answerOnly }),
  })
  if (!res.ok || !res.body) throw await failure(res)
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    let end
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const type = raw.match(/^event: (.*)$/m)?.[1]
      const data = raw.match(/^data: (.*)$/m)?.[1]
      if (type && data !== undefined) yield { type, data: JSON.parse(data) } as AskEvent
    }
  }
}
