/**
 * HoldMicFab — the mobile bottom-bar voice button: press-and-HOLD to record.
 *
 * UX (docs/07 §7.3 walkie-talkie, applied to the global FAB): the user holds
 * the mic to record; releasing stops recording and sends the audio to
 * /assistant/transcribe. The transcript then appears in a toast-style card
 * (same visual language as Toast.tsx) floating above the bottom bar, with
 * «ادامه در دستیار» (→ /quick-entry with { state: { voiceText } }, where
 * QuickEntryPage auto-parses it) and «بستن» actions.
 *
 * Pressing starts a TAP_MS timer: releasing before it fires is a quick tap and
 * keeps the old behaviour — navigate to /quick-entry — WITHOUT ever touching
 * the microphone. Only a hold longer than TAP_MS requests mic access and
 * records. So the text-input page stays reachable and taps never trigger a
 * permission prompt.
 *
 * v0.7.4: the assistant is Pro-gated (symbolic). For non-Pro users the button
 * is a plain link to the symbolic checkout — no recording, no transcribe call,
 * no navigation to /quick-entry. Every entry point must funnel there.
 *
 * The card is portalled to <body>: the nav's backdrop-blur makes the nav a
 * containing block, so a fixed child would be positioned relative to the nav
 * box instead of the viewport. Both card and pill are md:hidden like the nav.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import clsx from 'clsx'
import { useNavigate, Link } from 'react-router-dom'
import { AlertCircle, Check, Loader2, Lock, Mic, MicOff, X } from 'lucide-react'
import { useTranscribe } from '@/api/assistant'
import { ApiError } from '@/api/client'
import { pickMimeType } from '@/lib/recordMime'
import { PRO_CHECKOUT_ROUTE, usePro } from '@/pro/ProProvider'

type Phase = 'idle' | 'awaiting' | 'recording' | 'transcribing' | 'result' | 'error'

/** Hold at least this long to record; a shorter press is a tap → /quick-entry. */
const TAP_MS = 300
/** Same thresholds as VoiceRecorder: a blob too small to carry speech is rejected. */
const MIN_BLOB_BYTES = 200
const MIN_DURATION_MS = 250
/** Cards auto-dismiss like toasts, with a longer read time for the transcript. */
const RESULT_TTL_MS = 15_000
const ERROR_TTL_MS = 8_000

export function HoldMicFab() {
  const navigate = useNavigate()
  const transcribe = useTranscribe()
  const { isPro } = usePro()

  const [phase, setPhase] = useState<Phase>('idle')
  const [transcript, setTranscript] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const phaseRef = useRef<Phase>('idle')
  const pressTimerRef = useRef<number | undefined>(undefined)
  const mrRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const holdingRef = useRef(false)
  const pressStartRef = useRef(0)
  const pressEndedRef = useRef(false)
  const startedAtRef = useRef(0)
  const dismissTimerRef = useRef<number | undefined>(undefined)
  const mimeTypeRef = useRef<string | undefined>(undefined)

  useEffect(() => {
    phaseRef.current = phase
  }, [phase])

  const clearDismissTimer = useCallback(() => {
    window.clearTimeout(dismissTimerRef.current)
    dismissTimerRef.current = undefined
  }, [])

  const armDismissTimer = useCallback(
    (ttl: number) => {
      clearDismissTimer()
      dismissTimerRef.current = window.setTimeout(() => {
        setPhase('idle')
        setTranscript('')
        setErrorMsg('')
      }, ttl)
    },
    [clearDismissTimer],
  )

  const cleanupStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
  }, [])

  const reset = useCallback(() => {
    clearDismissTimer()
    setPhase('idle')
    setTranscript('')
    setErrorMsg('')
  }, [clearDismissTimer])

  /** Called from mr.onstop: turn the captured audio into a transcript card. */
  const finalizeRecording = useCallback(() => {
    cleanupStream()
    const durationMs = Date.now() - startedAtRef.current
    const blob = new Blob(chunksRef.current, { type: mimeTypeRef.current || 'audio/webm' })
    if (blob.size < MIN_BLOB_BYTES || durationMs < MIN_DURATION_MS) {
      setPhase('error')
      setErrorMsg('ضبط خیلی کوتاه بود. دکمه را نگه دار و دوباره صحبت کن.')
      armDismissTimer(ERROR_TTL_MS)
      return
    }
    transcribe.mutate(blob, {
      onSuccess: (data) => {
        if (!data.text.trim()) {
          setPhase('error')
          setErrorMsg('صدایی شنیده نشد. دوباره تلاش کن.')
          armDismissTimer(ERROR_TTL_MS)
          return
        }
        setTranscript(data.text)
        setPhase('result')
        armDismissTimer(RESULT_TTL_MS)
      },
      onError: (err) => {
        setPhase('error')
        setErrorMsg(err instanceof ApiError ? err.message : 'تبدیل صدا ناموفق بود.')
        armDismissTimer(ERROR_TTL_MS)
      },
    })
  }, [transcribe, cleanupStream, armDismissTimer])

  const beginRecording = useCallback(async () => {
    const busy =
      phaseRef.current === 'awaiting' ||
      phaseRef.current === 'recording' ||
      phaseRef.current === 'transcribing'
    if (busy) return
    clearDismissTimer()
    setErrorMsg('')
    setTranscript('')
    setPhase('awaiting')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      // the user may have released while the permission/stream was in flight
      if (pressEndedRef.current) {
        stream.getTracks().forEach((t) => t.stop())
        if (Date.now() - pressStartRef.current >= TAP_MS) {
          // a real hold whose stream only arrived after release → nothing captured
          setPhase('error')
          setErrorMsg('صدایی ضبط نشد. دوباره تلاش کن.')
          armDismissTimer(ERROR_TTL_MS)
        } else {
          setPhase('idle')
        }
        return
      }
      streamRef.current = stream
      const mimeType = pickMimeType()
      mimeTypeRef.current = mimeType
      const mr = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      chunksRef.current = []
      mr.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data)
      }
      mr.onstop = () => {
        finalizeRecording()
      }
      mr.start()
      mrRef.current = mr
      holdingRef.current = true
      startedAtRef.current = Date.now()
      setPhase('recording')
    } catch {
      cleanupStream()
      holdingRef.current = false
      pressEndedRef.current = true
      setPhase('error')
      setErrorMsg('دسترسی به میکروفون ممکن نیست. اجازه‌ی میکروفون را در مرورگر بررسی کن.')
      armDismissTimer(ERROR_TTL_MS)
    }
  }, [finalizeRecording, cleanupStream, clearDismissTimer, armDismissTimer])

  const stopRecording = useCallback(() => {
    holdingRef.current = false
    const mr = mrRef.current
    if (mr && mr.state === 'recording') {
      mr.stop() // fires ondataavailable then onstop → finalizeRecording
    }
  }, [])

  const cancelPressTimer = useCallback(() => {
    window.clearTimeout(pressTimerRef.current)
    pressTimerRef.current = undefined
  }, [])

  const handlePointerDown = (e: React.PointerEvent) => {
    e.preventDefault()
    pressStartRef.current = Date.now()
    pressEndedRef.current = false
    // only a hold longer than TAP_MS ever touches the microphone
    pressTimerRef.current = window.setTimeout(() => {
      pressTimerRef.current = undefined
      void beginRecording()
    }, TAP_MS)
  }

  /** Release on the button: quick tap → /quick-entry; hold → stop+transcribe. */
  const handlePointerUp = () => {
    if (pressEndedRef.current) return
    pressEndedRef.current = true
    if (pressTimerRef.current !== undefined) {
      // released before the recorder started → quick tap (old navigation)
      cancelPressTimer()
      navigate('/quick-entry')
      return
    }
    if (holdingRef.current) {
      setPhase('transcribing')
      stopRecording()
    }
  }

  /** Walkie-talkie: leaving the button while held stops the recording (no navigation). */
  const handlePointerLeave = () => {
    if (pressEndedRef.current) return
    pressEndedRef.current = true
    if (pressTimerRef.current !== undefined) {
      cancelPressTimer()
      return
    }
    if (holdingRef.current) {
      setPhase('transcribing')
      stopRecording()
    }
  }

  const continueToAssistant = () => {
    const text = transcript.trim()
    reset()
    // v0.7.2.9: location.state alone proved fragile in the field ("nothing
    // happens" after tapping the button): some mobile browsers drop the
    // history state on the in-app navigation, and a page refresh loses it
    // entirely. sessionStorage is the durable side-channel — QuickEntryPage
    // reads it when the router state is missing.
    try {
      if (text) sessionStorage.setItem('sfa:voiceText', text)
    } catch {
      // private mode / storage disabled — location.state still carries it
    }
    navigate('/quick-entry', { state: { voiceText: text } })
  }

  // cleanup on unmount
  useEffect(() => {
    return () => {
      pressEndedRef.current = true
      holdingRef.current = false
      window.clearTimeout(pressTimerRef.current)
      window.clearTimeout(dismissTimerRef.current)
      if (mrRef.current?.state === 'recording') {
        mrRef.current.stop()
      }
      cleanupStream()
    }
  }, [cleanupStream])

  const isRecording = phase === 'recording'
  const isTranscribing = phase === 'transcribing'
  const isBusy = isRecording || isTranscribing
  const showCard = phase === 'result' || phase === 'error'
  const label = isRecording ? 'در حال ضبط…' : isTranscribing ? 'در حال تبدیل…' : 'ثبت صوتی'

  // v0.7.4: non-Pro users never reach the microphone — the FAB is a plain
  // link to the symbolic checkout (assistant is Pro-only).
  if (!isPro) {
    return (
      <>
        <Link
          to={PRO_CHECKOUT_ROUTE}
          aria-label="دستیار هوشمند — نیازمند اشتراک پرو"
          className="grid size-16 touch-none select-none place-items-center rounded-full border-4 border-white bg-gradient-to-tr from-primary-900 via-primary-800 to-primary-400 text-white shadow-float transition-all active:scale-95"
        >
          <Lock className="size-8 drop-shadow" strokeWidth={2.3} aria-hidden />
        </Link>
        <span className="mt-1 text-[10px] font-bold text-primary-600">پرو</span>
      </>
    )
  }

  return (
    <>
      <button
        type="button"
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
        onPointerLeave={handlePointerLeave}
        onPointerCancel={handlePointerLeave}
        onContextMenu={(e) => e.preventDefault()}
        disabled={isBusy}
        aria-label={
          isRecording
            ? 'در حال ضبط — برای پایان رها کن'
            : isTranscribing
              ? 'در حال تبدیل صدا به متن…'
              : 'ضبط صدا (نگه دار و صحبت کن)'
        }
        className={clsx(
          'grid size-16 touch-none select-none place-items-center rounded-full border-4 border-white text-white shadow-float transition-all active:scale-95',
          isRecording
            ? 'bg-expense-500'
            : 'bg-gradient-to-tr from-primary-900 via-primary-800 to-primary-400',
          isBusy && 'cursor-progress',
        )}
      >
        {isTranscribing ? (
          <Loader2 className="size-8 animate-spin drop-shadow" aria-hidden />
        ) : isRecording ? (
          <>
            <MicOff className="size-8 drop-shadow" aria-hidden />
            <span
              className="absolute inset-0 animate-ping rounded-full bg-expense-500/60"
              aria-hidden
            />
          </>
        ) : (
          <Mic className="size-8 drop-shadow" strokeWidth={2.3} aria-hidden="true" />
        )}
      </button>
      <span
        className={clsx(
          'mt-1 text-[10px] font-bold',
          isRecording ? 'text-expense-600' : 'text-primary-600',
        )}
      >
        {label}
      </span>

      {createPortal(
        <div
          role="status"
          aria-live="polite"
          className="pointer-events-none fixed inset-x-4 bottom-24 z-40 flex flex-col items-stretch gap-2 md:hidden"
        >
          {/* hold hint — appears while the user is recording */}
          {isRecording && (
            <div className="flex items-center justify-center gap-2 self-center rounded-full bg-expense-500 px-4 py-2 text-xs font-bold text-white shadow-card">
              <span className="relative flex size-2">
                <span
                  className="absolute inline-flex size-2 animate-ping rounded-full bg-white/70"
                  aria-hidden
                />
                <span className="relative inline-flex size-2 rounded-full bg-white" aria-hidden />
              </span>
              در حال ضبط… برای پایان، دکمه را رها کن
            </div>
          )}

          {/* transcript / error card — same visual language as Toast.tsx */}
          {showCard && (
            <div
              className={clsx(
                'pointer-events-auto w-full rounded-card px-4 py-3 text-sm font-bold text-white shadow-card',
                phase === 'error' ? 'bg-expense-500' : 'bg-primary-600',
              )}
            >
              {phase === 'error' ? (
                <>
                  <p className="flex items-center gap-1.5">
                    <AlertCircle className="size-4 shrink-0" aria-hidden />
                    {errorMsg}
                  </p>
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={reset}
                      className="flex-1 rounded-lg bg-white px-3 py-2 text-xs font-bold text-expense-600 active:scale-95"
                    >
                      متوجه شدم
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p className="flex items-center gap-1.5">
                    <Mic className="size-4 shrink-0" aria-hidden />
                    متن شنیده‌شده:
                  </p>
                  <p className="mt-1 max-h-28 overflow-auto whitespace-pre-wrap font-medium leading-6">
                    {transcript}
                  </p>
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={continueToAssistant}
                      className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-white px-3 py-2 text-xs font-bold text-primary-700 active:scale-95"
                    >
                      <Check className="size-4" aria-hidden />
                      ادامه در دستیار
                    </button>
                    <button
                      type="button"
                      onClick={reset}
                      aria-label="بستن جعبه متن"
                      className="grid place-items-center rounded-lg border border-white/40 px-3 py-2 text-xs font-bold text-white active:scale-95"
                    >
                      <X className="size-4" aria-hidden />
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>,
        document.body,
      )}
    </>
  )
}
