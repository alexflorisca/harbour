import type { LaunchProps } from '@raycast/api'
import { Answer, AskForm } from './parts/Answer'

export default function Ask({ arguments: given, fallbackText }: LaunchProps<{ arguments: Arguments.Ask }>) {
  const question = (given.question || fallbackText || '').trim()
  return question ? <Answer question={question} /> : <AskForm />
}
