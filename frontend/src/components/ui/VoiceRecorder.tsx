/**
 * VoiceRecorder — press-and-hold mic button with inline transcript box.
 *
 * UX (docs/07 §7.3): the user presses and HOLDS the mic button to record;
 * releasing stops recording and sends the audio to /assistant/transcribe.
 * The transcript then appears in an editable box on the same page, with
 * "تأیید" (confirm → onConfirm) and "ضبط دوباره" (re-record) buttons below.
 *
 * No navigation happens — recording and review are inline. Pointer events drive
 * the hold so it works for both mouse (desktop) and touch (mobile). The
 * MediaRecorder MIME type is picked from whatever the browser supports
 * (webm → mp4 → ogg → default), so Chrome, Edge, Firefox and Safari all work.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import clsx from 'clsx'
import { Check, Mic, MicOff, Loader2, RotateCcw, AlertCircle } from 'lucide-react'
import { useTranscribe } from '@/api/assistant'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/Button'
import { pickMimeType } from '@/lib/recordMime'

type Phase = 'idle' | 'recording' | 'transcribing' | 'review' | 'error'

export interface VoiceRecorderProps {
  /** Called when the user taps "تأیید" with the (possibly edited) transcript. */
  onConfirm: (text: string) => void
  /** Disable the whole control (e.g. while a parse is in flight). */
  disabled?: boolean
  /** Compact layout for tight spaces (dashboard card). */
  compact?: boolean
  className?: string
}

export function VoiceRecorder({ onConfirm, disabled, compact, className }: VoiceRecorderProps) {
  const transcribe = useTranscribe()

  const [phase, setPhase] = useState<Phase>('idle')
  const [transcript, setTranscript] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const holdingRef = useRef(false)
  const startedAtRef = useRef(0)

  const cleanupStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
  }, [])

  const stopRecording = useCallback(() => {
    if (!holdingRef.current) return
    holdingRef.current = false
    const mr = mediaRecorderRef.current
    if (mr && mr.state === 'recording') {
      mr.stop() // fires ondataavailable then onstop
    }
  }, [])

  const startRecording = useCallback(async () => {
    if (disabled || holdingRef.current) return
    setErrorMsg('')
    setTranscript('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const mimeType = pickMimeType()
      const mr = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      chunksRef.current = []
      mr.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data)
      }
      mr.onstop = () => {
        cleanupStream()
        const durationMs = Date.now() - startedAtRef.current
        const blob = new Blob(chunksRef.current, {
          type: mimeType || 'audio/webm',
        })
        // a tap too short to capture any audio → ask to try again
        if (blob.size < 200 || durationMs < 250) {
          setPhase('error')
          setErrorMsg('ضبط خیلی کوتاه بود. دکمه را نگه دار و دوباره صحبت کن.')
          return
        }
        setPhase('transcribing')
        transcribe.mutate(blob, {
          onSuccess: (data) => {
            if (!data.text.trim()) {
              setPhase('error')
              setErrorMsg('صدایی شنیده نشد. دوباره تلاش کن.')
              return
            }
            setTranscript(data.text)
            setPhase('review')
          },
          onError: (err) => {
            setPhase('error')
            setErrorMsg(err instanceof ApiError ? err.message : 'تبدیل صدا ناموفق بود.')
          },
        })
      }
      mr.start()
      mediaRecorderRef.current = mr
      holdingRef.current = true
      startedAtRef.current = Date.now()
      setPhase('recording')
    } catch {
      cleanupStream()
      holdingRef.current = false
      setPhase('error')
      setErrorMsg('دسترسی به میکروفون ممکن نیست. اجازه‌ی میکروفون را در مرورگر بررسی کن.')
    }
  }, [disabled, transcribe, cleanupStream])

  // stop recording if the pointer leaves the button while held (walkie-talkie)
  const handlePointerDown = (e: React.PointerEvent) => {
    e.preventDefault()
    void startRecording()
  }
  const handlePointerUp = () => stopRecording()
  const handlePointerLeave = () => stopRecording()
  const handleContextMenu = (e: React.MouseEvent) => e.preventDefault()

  const reset = () => {
    setPhase('idle')
    setTranscript('')
    setErrorMsg('')
  }

  const confirm = () => {
    const t = transcript.trim()
    if (!t) return
    onConfirm(t)
    reset()
  }

  // cleanup on unmount
  useEffect(() => {
    return () => {
      holdingRef.current = false
      if (mediaRecorderRef.current?.state === 'recording') {
        mediaRecorderRef.current.stop()
      }
      cleanupStream()
    }
  }, [cleanupStream])

  const isBusy = phase === 'recording' || phase === 'transcribing'

  return (
    <div className={clsx('space-y-2', className)}>
      {/* mic button — press and hold */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onPointerDown={handlePointerDown}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerLeave}
          onPointerCancel={handlePointerUp}
          onContextMenu={handleContextMenu}
          disabled={disabled || isBusy}
          aria-label={phase === 'recording' ? 'در حال ضبط — برای توقف رها کن' : 'ضبط صدا (نگه دار)'}
          className={clsx(
            'relative flex shrink-0 select-none items-center justify-center rounded-full transition-colors',
            'touch-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600',
            compact ? 'size-11' : 'size-14',
            phase === 'recording'
              ? 'bg-expense-500 text-white'
              : 'bg-primary-600 text-white hover:bg-primary-700',
            disabled && 'cursor-not-allowed opacity-60',
          )}
        >
          {phase === 'transcribing' ? (
            <Loader2 className={clsx(compact ? 'size-5' : 'size-6', 'animate-spin')} aria-hidden />
          ) : phase === 'recording' ? (
            <>
              <MicOff className={clsx(compact ? 'size-5' : 'size-6')} aria-hidden />
              <span
                className={clsx(
                  'absolute inset-0 animate-ping rounded-full bg-expense-500/60',
                )}
                aria-hidden
              />
            </>
          ) : (
            <Mic className={clsx(compact ? 'size-5' : 'size-6')} aria-hidden />
          )}
        </button>
        <div className="min-w-0 text-sm">
          {phase === 'recording' && (
            <p className="font-medium text-expense-600">
              در حال ضبط… دکمه را نگه دار و صحبت کن. برای پایان رها کن.
            </p>
          )}
          {phase === 'transcribing' && <p className="text-ink-500">در حال تبدیل صدا به متن…</p>}
          {phase === 'idle' && (
            <p className="text-ink-400">
              دکمه‌ی میکروفون را نگه دار و فرمانت را بگو، سپس رها کن.
            </p>
          )}
          {phase === 'error' && (
            <p className="flex items-center gap-1.5 text-expense-600">
              <AlertCircle className="size-4" aria-hidden />
              {errorMsg}
            </p>
          )}
        </div>
      </div>

      {/* transcript review box — appears after a successful transcription */}
      {phase === 'review' && (
        <div className="rounded-xl border border-primary-100 bg-primary-50/40 p-3">
          <p className="mb-2 flex items-center gap-1.5 text-xs font-medium text-primary-700">
            <Mic className="size-3.5" aria-hidden />
            متن شنیده‌شده (می‌توانی ویرایش کنی):
          </p>
          <textarea
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            autoFocus
            rows={2}
            className="w-full resize-none rounded-lg border border-ink-200 bg-white px-3 py-2 text-sm text-ink-900 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
          />
          <div className="mt-2 flex gap-2">
            <Button type="button" size="sm" onClick={confirm} className="flex-1">
              <Check className="size-4" aria-hidden />
              تأیید
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={reset}>
              <RotateCcw className="size-4" aria-hidden />
              ضبط دوباره
            </Button>
          </div>
        </div>
      )}

      {/* error retry */}
      {phase === 'error' && (
        <Button type="button" size="sm" variant="secondary" onClick={reset}>
          <RotateCcw className="size-4" aria-hidden />
          ضبط دوباره
        </Button>
      )}

      {/* surface transcribe errors that slipped past the phase flow */}
      {transcribe.isError && phase !== 'error' && (
        <p className="flex items-center gap-1.5 text-xs text-expense-600">
          <AlertCircle className="size-4" aria-hidden />
          {transcribe.error instanceof ApiError
            ? transcribe.error.message
            : 'تبدیل صدا ناموفق بود.'}
        </p>
      )}
    </div>
  )
}
