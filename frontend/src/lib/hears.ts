import type { Capabilities } from '../api'

/** Whether something to do can be spoken here: the server has to be able to read recordings. */
export const hearsCommands = (caps?: Capabilities) => !!caps && caps.voice_commands !== 'off' && caps.transcription
