/** A YouTube video found in an address: its id, and where to start playing in seconds (0 for the start). */
export interface YoutubeVideo {
  id: string
  start: number
}

const ID = /^[\w-]{11}$/
const HOSTS = /^(?:(?:www|m|music)\.)?(?:youtube\.com|youtube-nocookie\.com)$/

/**
 * The video an address points at, for a watch page, a short link (youtu.be), a Short, a live stream or an embed.
 * Anything else on YouTube (a channel, a playlist alone, the home page) is not a video, so it stays a link.
 */
export function youtubeVideo(text: string): YoutubeVideo | null {
  const trimmed = text.trim()
  if (!trimmed || /\s/.test(trimmed)) return null
  let url: URL
  try {
    url = new URL(/^[a-z]+:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`)
  } catch {
    return null
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') return null
  const host = url.hostname.toLowerCase()
  const parts = url.pathname.split('/').filter(Boolean)
  let id: string | undefined
  if (host === 'youtu.be' || host === 'www.youtu.be') id = parts[0]
  else if (HOSTS.test(host)) {
    if (parts[0] === 'watch') id = url.searchParams.get('v') ?? undefined
    else if (['shorts', 'live', 'embed', 'v'].includes(parts[0])) id = parts[1]
  }
  if (!id || !ID.test(id)) return null
  return { id, start: startSeconds(url.searchParams.get('t') ?? url.searchParams.get('start')) }
}

/** `t=90`, `t=90s` or `t=1h2m3s`, as YouTube's share links write a start time. */
function startSeconds(t: string | null): number {
  if (!t) return 0
  if (/^\d+s?$/.test(t)) return parseInt(t, 10)
  const m = t.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/)
  if (!m) return 0
  return (parseInt(m[1] ?? '0') * 60 + parseInt(m[2] ?? '0')) * 60 + parseInt(m[3] ?? '0')
}

/** The video's own page, which is what the note keeps and what other apps get when the video is copied. */
export function youtubeWatchUrl({ id, start }: YoutubeVideo): string {
  return `https://www.youtube.com/watch?v=${id}${start ? `&t=${start}s` : ''}`
}
