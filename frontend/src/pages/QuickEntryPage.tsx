/**
 * Assistant page (docs/07). Persian natural-language commands → preview → confirm.
 *
 * Voice input is a press-and-hold VoiceRecorder: hold the mic to record, release
 * to transcribe, review the transcript in an inline box, then "تأیید" to send.
 * Typed commands still go through the textarea + "ارسال" button.
 *
 * Nothing is written to the ledger until the user taps "تأیید". A preview
 * expires after 10 minutes (server-side); the confirm button is disabled then.
 */

import { useRef, useState, useEffect, useCallback } from 'react'
import { useLocation } from 'react-router-dom'
import { Send, Check, X, AlertCircle } from 'lucide-react'
import { useToast } from '@/components/ui/useToast'
import { Button } from '@/components/ui/Button'
import { PageHeader } from '@/components/ui/PageHeader'
import { Card } from '@/components/ui/primitives'
import { DateField } from '@/components/ui/DateField'
import { VoiceRecorder } from '@/components/ui/VoiceRecorder'
import { formatJalaliInput, isoToJalali } from '@/lib/jalali'
import {
  useParseCommand,
  useConfirmOperation,
  useRejectOperation,
  useAnswerOperation,
  type AssistantPreview,
} from '@/api/assistant'
import { ApiError } from '@/api/client'

/** v0.7.2.9: durable voice-transcript handoff. HoldMicFab also writes
 * sessionStorage because history state can be dropped by some mobile
 * browsers (user report: «ادامه در دستیار» did nothing). Read-once. */
const VOICE_STORAGE_KEY = 'sfa:voiceText'

function readStoredVoiceText(): string {
  try {
    const v = sessionStorage.getItem(VOICE_STORAGE_KEY)
    if (v) sessionStorage.removeItem(VOICE_STORAGE_KEY)
    return v ?? ''
  } catch {
    return ''
  }
}

export function QuickEntryPage() {
  const toast = useToast()
  const location = useLocation()
  const [text, setText] = useState(() => {
    const v = (location.state as { voiceText?: string } | null)?.voiceText
    return v ?? ''
  })
  const [preview, setPreview] = useState<AssistantPreview | null>(null)
  const consumedVoiceRef = useRef(false)

  const parse = useParseCommand()
  const confirm = useConfirmOperation()
  const reject = useRejectOperation()
  const answer = useAnswerOperation()

  const onParseSuccess = useCallback((data: AssistantPreview) => {
    setPreview(data)
    if (data.status === 'unknown') {
      toast('متوجه نشدم؛ فرمان را کامل‌تر بنویسید (مبلغ، جهت و طرف حساب).', 'error')
    }
  }, [toast])

  const sendCommand = (cmdText?: string) => {
    const t = (cmdText ?? text).trim()
    if (!t) return
    parse.mutate(t, {
      onSuccess: onParseSuccess,
      onError: (err) => toast(err instanceof ApiError ? err.message : 'خطا در پردازش.', 'error'),
    })
  }

  const handleVoiceConfirm = (voiceText: string) => {
    setText(voiceText)
    sendCommand(voiceText)
  }

  // receive a voice transcript confirmed on another page (e.g. dashboard mic).
  // v0.7.2.9: fall back to the sessionStorage copy when the router state was
  // dropped — the old code silently did nothing in that case. The guard is
  // per-state (not a one-shot ref): a SECOND voice note navigates here again
  // with a NEW state object and must be parsed too.
  useEffect(() => {
    const fromState = (location.state as { voiceText?: string } | null)?.voiceText
    const voiceText = fromState ?? (consumedVoiceRef.current ? '' : readStoredVoiceText())
    if (voiceText) {
      consumedVoiceRef.current = true
      setText(voiceText)
      sendCommand(voiceText)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.state])

  const sendAnswer = (ans: string) => {
    if (!preview) return
    answer.mutate(
      { operationId: preview.operation_id, answer: ans },
      {
        onSuccess: (data) => setPreview(data),
        onError: (err) => toast(err instanceof ApiError ? err.message : 'خطا.', 'error'),
      },
    )
  }

  const doConfirm = () => {
    if (!preview) return
    confirm.mutate(preview.operation_id, {
      onSuccess: (data) => {
        setPreview(data)
        if (data.status === 'executed') {
          toast('ثبت شد.')
          setText('')
        }
      },
      onError: (err) => toast(err instanceof ApiError ? err.message : 'تأیید ناموفق.', 'error'),
    })
  }

  const doReject = () => {
    if (!preview) return
    reject.mutate(preview.operation_id, {
      onSuccess: (data) => {
        setPreview(data)
        toast('لغو شد.')
        setText('')
      },
      onError: (err) => toast(err instanceof ApiError ? err.message : 'خطا.', 'error'),
    })
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="دستیار هوشمند"
        description="فرمان خود را به فارسی بنویسید یا بگویید. قبل از ثبت، پیش‌نمایش را تأیید کنید."
      />

      {/* command input */}
      <Card>
        <div className="flex gap-2">
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                sendCommand()
              }
            }}
            placeholder="فرمان خود را بنویسید؛ مثلاً ثبت درآمد، هزینه، چک، بدهی یا مطالبات…"
            rows={2}
            className="flex-1 resize-none rounded-xl border border-ink-200 bg-white px-3 py-2 text-sm text-ink-900 placeholder:text-ink-400 focus:border-emerald-500 focus:outline-none focus:ring-1 focus:ring-emerald-500"
          />
          <Button
            type="button"
            size="sm"
            onClick={() => sendCommand()}
            loading={parse.isPending}
            disabled={!text.trim() || parse.isPending}
            className="self-end"
          >
            <Send className="size-4" aria-hidden />
            ارسال
          </Button>
        </div>

        {/* voice input — press and hold the mic, review the transcript inline */}
        <VoiceRecorder
          onConfirm={handleVoiceConfirm}
          disabled={parse.isPending}
          className="mt-3"
        />
      </Card>

      {/* preview */}
      {preview && (
        <PreviewCard
          preview={preview}
          onConfirm={doConfirm}
          onReject={doReject}
          onAnswer={sendAnswer}
          confirming={confirm.isPending}
        />
      )}

      {parse.isError && (
        <Card>
          <div className="flex items-center gap-2 text-sm text-red-600">
            <AlertCircle className="size-4" aria-hidden />
            {parse.error instanceof ApiError ? parse.error.message : 'خطا در پردازش فرمان.'}
          </div>
        </Card>
      )}
    </div>
  )
}

function PreviewCard({
  preview,
  onConfirm,
  onReject,
  onAnswer,
  confirming,
}: {
  preview: AssistantPreview
  onConfirm: () => void
  onReject: () => void
  onAnswer: (answer: string) => void
  confirming: boolean
}) {
  // v0.7.2.9: the free-text answer box was submit-on-Enter only — on mobile
  // there is no Enter key that submits, so extra descriptions could never be
  // sent. The box is now a controlled input with its own «ارسال» button.
  const [answerText, setAnswerText] = useState('')
  // v0.7.2.10: the Jalali calendar's selected date (Gregorian ISO) for
  // date-type clarification questions (e.g. «سررسید چک چه روزی است؟»).
  const [dateIso, setDateIso] = useState<string | null>(null)

  const submitAnswer = () => {
    const t = answerText.trim()
    if (!t) return
    onAnswer(t)
    setAnswerText('')
  }
  if (preview.status === 'unknown') {
    return (
      <Card>
        <p className="text-sm text-ink-600">{preview.summary}</p>
      </Card>
    )
  }

  if (preview.status === 'query') {
    return (
      <Card>
        <p className="text-sm font-medium text-ink-900">{preview.query_answer}</p>
        {preview.query_sources.length > 0 && (
          <p className="mt-2 text-xs text-ink-400">منبع: {preview.query_sources.join('، ')}</p>
        )}
      </Card>
    )
  }

  if (preview.status === 'needs_clarification') {
    // v0.7.2.10: a date question gets the Jalali calendar (DateField), not a
    // free-text box — the user asked to pick «سررسید چک» from a calendar.
    const wantsDate = preview.clarification_input === 'date'
    return (
      <Card>
        <p className="text-sm font-medium text-ink-900">{preview.clarification_question}</p>
        {preview.clarification_options.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {preview.clarification_options.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onAnswer(opt.value)}
                className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-100"
              >
                {opt.label}
              </button>
            ))}
          </div>
        )}
        {wantsDate ? (
          <div className="mt-3">
            <DateField
              label="تاریخ"
              value={dateIso}
              onChange={(iso) => {
                if (!iso) return
                setDateIso(iso)
                // the calendar's Gregorian ISO → Jalali text the parser
                // understands («۱۴۰۵/۰۹/۲۵»); send immediately on pick.
                const jalali = isoToJalali(iso)
                if (jalali) onAnswer(formatJalaliInput(jalali[0], jalali[1], jalali[2]))
              }}
            />
          </div>
        ) : (
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              value={answerText}
              onChange={(e) => setAnswerText(e.target.value)}
              placeholder="یا پاسخ خود را بنویسید…"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  submitAnswer()
                }
              }}
              className="min-w-0 flex-1 rounded-lg border border-ink-200 px-3 py-1.5 text-sm focus:border-emerald-500 focus:outline-none"
            />
            <Button
              type="button"
              size="sm"
              onClick={submitAnswer}
              disabled={!answerText.trim()}
              className="shrink-0"
            >
              <Send className="size-4" aria-hidden />
              ارسال
            </Button>
          </div>
        )}
      </Card>
    )
  }

  if (preview.status === 'executed') {
    return (
      <Card>
        <div className="flex items-center gap-2 text-sm text-emerald-700">
          <Check className="size-4" aria-hidden />
          {preview.summary}
        </div>
      </Card>
    )
  }

  if (preview.status === 'rejected') {
    return (
      <Card>
        <div className="flex items-center gap-2 text-sm text-ink-500">
          <X className="size-4" aria-hidden />
          {preview.summary}
        </div>
      </Card>
    )
  }

  if (preview.status === 'expired') {
    return (
      <Card>
        <div className="flex items-center gap-2 text-sm text-amber-600">
          <AlertCircle className="size-4" aria-hidden />
          پیش‌نمایش منقضی شده است. دوباره فرمان را ارسال کنید.
        </div>
      </Card>
    )
  }

  // awaiting_confirmation
  return (
    <Card>
      <div className="space-y-3">
        <p className="text-sm font-medium text-ink-900">{preview.summary}</p>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
          {preview.amount_toman != null && (
            <>
              <dt className="text-ink-400">مبلغ</dt>
              <dd className="font-medium text-ink-900">
                {preview.amount_toman.toLocaleString('fa-IR')} تومان
              </dd>
            </>
          )}
          {preview.occurred_on_jalali && (
            <>
              <dt className="text-ink-400">تاریخ</dt>
              <dd className="text-ink-900">{preview.occurred_on_jalali}</dd>
            </>
          )}
          {preview.account && (
            <>
              <dt className="text-ink-400">حساب</dt>
              <dd className="text-ink-900">{preview.account.name}</dd>
            </>
          )}
          {preview.to_account && (
            <>
              <dt className="text-ink-400">به حساب</dt>
              <dd className="text-ink-900">{preview.to_account.name}</dd>
            </>
          )}
          {preview.category && (
            <>
              <dt className="text-ink-400">دسته</dt>
              <dd className="text-ink-900">{preview.category.name}</dd>
            </>
          )}
          {preview.party && (
            <>
              <dt className="text-ink-400">شخص</dt>
              <dd className="text-ink-900">{preview.party.name}</dd>
            </>
          )}
        </dl>
        <div className="flex gap-2 pt-1">
          <Button
            type="button"
            size="sm"
            onClick={onConfirm}
            loading={confirming}
            className="flex-1"
          >
            <Check className="size-4" aria-hidden />
            تأیید و ثبت
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={onReject}>
            <X className="size-4" aria-hidden />
            لغو
          </Button>
        </div>
      </div>
    </Card>
  )
}
