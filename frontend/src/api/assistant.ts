/** Assistant API hooks (docs/07). Parse → preview → confirm/reject pipeline. */

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { apiRequest } from './client'
import { newIdempotencyKey } from './idempotency'

export interface NameRef {
  id: string
  name: string
}

export interface ClarificationOption {
  label: string
  value: string
}

export type AssistantStatus =
  | 'awaiting_confirmation'
  | 'needs_clarification'
  | 'unknown'
  | 'query'
  | 'expired'
  | 'executed'
  | 'rejected'
  | 'failed'

export interface AssistantPreview {
  operation_id: string
  intent: string
  status: AssistantStatus
  summary: string
  amount_toman: number | null
  amount_rial: number | null
  occurred_on: string | null
  occurred_on_jalali: string | null
  party: NameRef | null
  account: NameRef | null
  to_account: NameRef | null
  category: NameRef | null
  direction: string | null
  new_party_suggested: boolean
  clarification_question: string | null
  clarification_options: ClarificationOption[]
  /** v0.7.2.10: "date" → collect the answer with the Jalali calendar picker. */
  clarification_input?: 'text' | 'date'
  query_answer: string | null
  query_sources: string[]
  result: Record<string, unknown> | null
  expires_at: string | null
  created_at: string | null
}

export interface AssistantTranscript {
  text: string
  language: string
}

export function useParseCommand() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (text: string) => {
      const res = await apiRequest<AssistantPreview>('/assistant/commands', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': newIdempotencyKey() },
        body: JSON.stringify({ text }),
      })
      return res.data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['transactions'] }),
  })
}

export function useAnswerOperation() {
  return useMutation({
    mutationFn: async ({ operationId, answer }: { operationId: string; answer: string }) => {
      const res = await apiRequest<AssistantPreview>(
        `/assistant/operations/${operationId}/answer`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Idempotency-Key': newIdempotencyKey() },
          body: JSON.stringify({ answer }),
        },
      )
      return res.data
    },
  })
}

export function useConfirmOperation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (operationId: string) => {
      const res = await apiRequest<AssistantPreview>(
        `/assistant/operations/${operationId}/confirm`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': newIdempotencyKey() },
        },
      )
      return res.data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['accounts'] })
    },
  })
}

export function useRejectOperation() {
  return useMutation({
    mutationFn: async (operationId: string) => {
      const res = await apiRequest<AssistantPreview>(
        `/assistant/operations/${operationId}/reject`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': newIdempotencyKey() },
        },
      )
      return res.data
    },
  })
}

export function useTranscribe() {
  return useMutation({
    mutationFn: async (audio: Blob) => {
      const form = new FormData()
      form.append('audio', audio, 'voice.webm')
      const res = await apiRequest<AssistantTranscript>('/assistant/transcribe', {
        method: 'POST',
        headers: { 'Idempotency-Key': newIdempotencyKey() },
        body: form,
      })
      return res.data
    },
  })
}
