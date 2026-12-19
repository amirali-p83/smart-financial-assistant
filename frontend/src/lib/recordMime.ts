/**
 * pickMimeType — choose the first MediaRecorder MIME type the current browser
 * supports (webm → mp4 → ogg → browser default). Shared by VoiceRecorder
 * (in-page recorder) and HoldMicFab (bottom-bar FAB) so both capture in the
 * same best-supported format. It lives outside the component files because
 * react-refresh only allows component exports there.
 */

export function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined') return undefined
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/ogg;codecs=opus',
    '', // default — always "supported"
  ]
  for (const c of candidates) {
    if (!c || MediaRecorder.isTypeSupported(c)) return c || undefined
  }
  return undefined
}
