import { toast } from 'sonner'

/** A message to send someone: where Harbour is and the one thing to do there. Uses the address this page is open
 * at, so it follows the server wherever it moves. */
function inviteMessage(email: string) {
  return (
    `I’ve set you up on Harbour, where I keep my notes, files and email in one searchable place. ` +
    `Open ${window.location.origin} and tap Sign in with Google, using ${email}. That’s all: your notes are only yours.`
  )
}

export async function copyInvite(email: string, done = 'Invite copied') {
  try {
    await navigator.clipboard.writeText(inviteMessage(email))
    toast.success(done, { description: 'The invite message is copied: paste it to them in a message or email.' })
  } catch {
    toast.success(done, { description: inviteMessage(email) })
  }
}
