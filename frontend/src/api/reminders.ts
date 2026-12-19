/**
 * Reminder & notification hooks (phase 6, docs/05 «یادآوری و اعلان»).
 *
 * Reads: the user's scheduled reminders (pending/sent) and their in-app
 * notifications. Writes: dismiss a reminder, mark one/all notifications read.
 * The bell in the top bar polls `unread-count` cheaply.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiListRequest, apiRequest } from './client'
import type { components } from '@/api/schema'

type S = components['schemas']
export type ReminderView = S['ReminderView']
export type NotificationView = S['NotificationView']
export type UnreadCountView = S['UnreadCountView']
export type ReminderSource = S['ReminderSource']
export type ReminderStatus = S['ReminderStatus']

// ---------------------------------------------------------------------------
// Reminders
// ---------------------------------------------------------------------------

export function useReminders() {
  return useQuery({
    queryKey: ['reminders'],
    queryFn: async () => (await apiListRequest<ReminderView>('/reminders')).data,
    staleTime: 60_000,
  })
}

export function useDismissReminder() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (reminderId: string) =>
      (await apiRequest<ReminderView>(`/reminders/${reminderId}/dismiss`, { method: 'POST' })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['reminders'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Notifications
// ---------------------------------------------------------------------------

export function useNotifications(unreadOnly = false) {
  return useQuery({
    queryKey: ['notifications', { unreadOnly }],
    queryFn: async () =>
      (await apiListRequest<NotificationView>(`/notifications?unread_only=${unreadOnly}`)).data,
    staleTime: 30_000,
  })
}

/** Light poll for the top-bar bell; refetch every minute while the tab is up. */
export function useUnreadCount() {
  return useQuery({
    queryKey: ['notifications', 'unread-count'],
    queryFn: async () => (await apiRequest<UnreadCountView>('/notifications/unread-count')).data,
    staleTime: 30_000,
    refetchInterval: 60_000,
  })
}

export function useMarkNotificationRead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (notificationId: string) =>
      (await apiRequest<NotificationView>(`/notifications/${notificationId}/read`, { method: 'POST' }))
        .data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['notifications'] })
    },
  })
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      (await apiRequest<UnreadCountView>('/notifications/read-all', { method: 'POST' })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['notifications'] })
    },
  })
}
