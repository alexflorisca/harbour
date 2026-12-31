import { describe, expect, it } from 'vitest'
import { youtubeVideo, youtubeWatchUrl } from './youtube'

describe('youtubeVideo', () => {
  it.each([
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 0],
    ['https://youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&index=2', 0],
    ['https://m.youtube.com/watch?v=dQw4w9WgXcQ', 0],
    ['https://music.youtube.com/watch?v=dQw4w9WgXcQ', 0],
    ['https://youtu.be/dQw4w9WgXcQ?si=abc', 0],
    ['youtu.be/dQw4w9WgXcQ', 0],
    ['  https://www.youtube.com/shorts/dQw4w9WgXcQ\n', 0],
    ['https://www.youtube.com/live/dQw4w9WgXcQ?feature=share', 0],
    ['https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=42', 42],
    ['https://youtu.be/dQw4w9WgXcQ?t=90', 90],
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1m30s', 90],
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1h2m3s', 3723],
  ])('finds the video in %s', (url, start) => {
    expect(youtubeVideo(url)).toEqual({ id: 'dQw4w9WgXcQ', start })
  })

  it.each([
    'https://www.youtube.com/',
    'https://www.youtube.com/@somechannel',
    'https://www.youtube.com/feed/subscriptions',
    'https://www.youtube.com/playlist?list=PL123',
    'https://notyoutube.com/watch?v=dQw4w9WgXcQ',
    'watch this https://youtu.be/dQw4w9WgXcQ',
    'javascript:alert(1)//youtu.be/dQw4w9WgXcQ',
    'https://youtu.be/short',
  ])('leaves %s as a link', (url) => {
    expect(youtubeVideo(url)).toBeNull()
  })
})

describe('youtubeWatchUrl', () => {
  it('keeps the start time', () => {
    expect(youtubeWatchUrl({ id: 'dQw4w9WgXcQ', start: 90 })).toBe('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=90s')
    expect(youtubeWatchUrl({ id: 'dQw4w9WgXcQ', start: 0 })).toBe('https://www.youtube.com/watch?v=dQw4w9WgXcQ')
  })
})
