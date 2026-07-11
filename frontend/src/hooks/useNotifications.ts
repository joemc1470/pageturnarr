import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../api/client';

/**
 * Notification-channel hooks — CRUD + test over /api/notifications
 * (backend/app/routers/notifications.py). A channel is a DB-configured
 * fan-out target: a `type` (discord/email/telegram/webhook), a `config` JSON
 * blob of that channel's delivery settings, and an `events` subset selecting
 * which notify events fire it (grab / import / fail).
 *
 * Contract notes:
 *  - POST/PATCH accept the full shape: `config` is a real JSON object and
 *    `events` a real list. The router normalizes `events` to a valid subset
 *    (falling back to all three when empty), so the server is the final say.
 *  - PATCH is exclude_unset; we send the whole form on save.
 *  - GET returns a plain JSON array; we unwrap defensively.
 */

export type NotificationType = 'discord' | 'email' | 'telegram' | 'webhook';

/** The events a channel can subscribe to — mirrors NOTIFICATION_EVENTS. */
export type NotificationEvent = 'grab' | 'import' | 'fail';
export const ALL_EVENTS: NotificationEvent[] = ['grab', 'import', 'fail'];

export const EVENT_LABELS: Record<NotificationEvent, string> = {
  grab: 'On grab',
  import: 'On import',
  fail: 'On failure',
};

export interface NotificationConfig {
  id: number;
  name: string;
  type: NotificationType;
  enabled: boolean;
  /** Channel-specific delivery settings; shape depends on `type`. */
  config: Record<string, string>;
  events: NotificationEvent[];
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

/** Editor form state. */
export interface NotificationFormValues {
  name: string;
  type: NotificationType;
  enabled: boolean;
  config: Record<string, string>;
  events: NotificationEvent[];
}

export interface NotificationTestResult {
  notification_id: number;
  type: NotificationType;
  ok: boolean;
  detail: string | null;
}

const unwrap = <T,>(r: { data?: unknown }): T => {
  const data = r.data;
  return typeof data === 'object' && data !== null && 'data' in data
    ? (data as { data?: T }).data as T
    : data as T;
};

/**
 * Per-type config field descriptors — drives the dynamic editor form. `secret`
 * masks the field (tokens/webhooks). Keys mirror the backend's documented
 * config shape per NotificationType.
 */
export interface ChannelField {
  key: string;
  label: string;
  hint?: string;
  placeholder?: string;
  required?: boolean;
  secret?: boolean;
}

export const CHANNEL_FIELDS: Record<NotificationType, ChannelField[]> = {
  discord: [
    {
      key: 'webhook_url',
      label: 'Webhook URL',
      hint: 'Discord channel → Integrations → Webhooks → Copy URL',
      placeholder: 'https://discord.com/api/webhooks/…',
      required: true,
      secret: true,
    },
  ],
  email: [
    {
      key: 'to',
      label: 'To address',
      hint: 'Where notification emails are delivered',
      placeholder: 'you@example.com',
      required: true,
    },
  ],
  telegram: [
    {
      key: 'bot_token',
      label: 'Bot token',
      hint: 'From @BotFather',
      placeholder: '123456:ABC-DEF…',
      required: true,
      secret: true,
    },
    {
      key: 'chat_id',
      label: 'Chat ID',
      hint: 'The chat/channel id the bot posts to',
      placeholder: '-1001234567890',
      required: true,
    },
  ],
  webhook: [
    {
      key: 'url',
      label: 'URL',
      hint: 'PageTurnarr POSTs the event payload as JSON here',
      placeholder: 'https://example.com/hook',
      required: true,
    },
  ],
};

export const TYPE_LABELS: Record<NotificationType, string> = {
  discord: 'Discord',
  email: 'Email',
  telegram: 'Telegram',
  webhook: 'Webhook',
};

export function useNotifications() {
  return useQuery<NotificationConfig[]>({
    queryKey: ['notifications'],
    queryFn: () =>
      api.get('/notifications').then((r) => {
        const d = unwrap<NotificationConfig[] | { items?: NotificationConfig[] }>(r);
        return Array.isArray(d) ? d : d?.items ?? [];
      }),
    retry: false,
    staleTime: 30_000,
  });
}

export function useCreateNotification() {
  const qc = useQueryClient();
  return useMutation<NotificationConfig, Error, NotificationFormValues>({
    mutationFn: (v) => api.post('/notifications', v).then((r) => unwrap<NotificationConfig>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

export function useUpdateNotification() {
  const qc = useQueryClient();
  return useMutation<
    NotificationConfig,
    Error,
    { id: number; values: NotificationFormValues }
  >({
    mutationFn: ({ id, values }) =>
      api.patch(`/notifications/${id}`, values).then((r) => unwrap<NotificationConfig>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

/** Quick enable/disable without opening the editor. */
export function useToggleNotification() {
  const qc = useQueryClient();
  return useMutation<NotificationConfig, Error, { id: number; enabled: boolean }>({
    mutationFn: ({ id, enabled }) =>
      api.patch(`/notifications/${id}`, { enabled }).then((r) => unwrap<NotificationConfig>(r)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

export function useDeleteNotification() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => api.delete(`/notifications/${id}`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}

/** POST /notifications/{id}/test — sends a sample 'import' event. */
export function useTestNotification() {
  const qc = useQueryClient();
  return useMutation<NotificationTestResult, Error, number>({
    mutationFn: (id) => api.post(`/notifications/${id}/test`).then((r) => unwrap<NotificationTestResult>(r)),
    // last_error is persisted by the test endpoint; refresh so the row shows it.
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  });
}
