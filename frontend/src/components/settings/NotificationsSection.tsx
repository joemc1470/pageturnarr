import React, { useState } from 'react';
import { errorMessage } from '../../utils/errorMessage';
import {
  Plus,
  Pencil,
  Trash2,
  MessageSquare,
  Mail,
  Send,
  Webhook,
  Radio,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Bell,
} from 'lucide-react';
import { Button } from '../shared/Button';
import { Skeleton } from '../shared/Skeleton';
import { Toggle } from './SettingsLayout';
import { NotificationEditor } from './NotificationEditor';
import {
  useNotifications,
  useDeleteNotification,
  useToggleNotification,
  useTestNotification,
  TYPE_LABELS,
  EVENT_LABELS,
  type NotificationConfig,
  type NotificationType,
  type NotificationTestResult,
} from '../../hooks/useNotifications';

const TYPE_ICON: Record<NotificationType, React.ReactNode> = {
  discord: <MessageSquare size={16} />,
  email: <Mail size={16} />,
  telegram: <Send size={16} />,
  webhook: <Webhook size={16} />,
};

/** A short, non-secret summary of where this channel delivers. */
function targetSummary(n: NotificationConfig): string {
  const c = n.config ?? {};
  switch (n.type) {
    case 'discord':
      return c.webhook_url ? 'Webhook configured' : 'No webhook URL';
    case 'email':
      return c.to ?? 'No address';
    case 'telegram':
      return c.chat_id ? `Chat ${c.chat_id}` : 'No chat id';
    case 'webhook':
      return c.url ?? 'No URL';
    default:
      return '';
  }
}

const NotificationRow: React.FC<{ channel: NotificationConfig; onEdit: () => void }> = ({
  channel,
  onEdit,
}) => {
  const del = useDeleteNotification();
  const toggle = useToggleNotification();
  const test = useTestNotification();
  const [confirming, setConfirming] = useState(false);
  const [result, setResult] = useState<NotificationTestResult | null>(null);

  const runTest = () => {
    setResult(null);
    test.mutate(channel.id, {
      onSuccess: (r) => setResult(r),
      onError: (e: unknown) =>
        setResult({
          notification_id: channel.id,
          type: channel.type,
          ok: false,
          detail: errorMessage(e, 'Test failed'),
        }),
    });
  };

  return (
    <div className="flex flex-col gap-3 px-4 py-3.5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <span
            className={`mt-0.5 flex-shrink-0 ${channel.enabled ? 'text-accent' : 'text-text-tertiary'}`}
          >
            {TYPE_ICON[channel.type]}
          </span>

          <div className="flex flex-col gap-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <p className="text-card-title font-medium text-text-primary">{channel.name}</p>
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-micro font-medium uppercase tracking-wide bg-bg-tertiary text-text-tertiary">
                {TYPE_LABELS[channel.type]}
              </span>
            </div>
            <p className="text-sm text-text-tertiary truncate max-w-md">{targetSummary(channel)}</p>
            <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
              {channel.events.map((e) => (
                <span
                  key={e}
                  className="inline-flex items-center text-micro text-text-tertiary px-1.5 py-0.5 rounded bg-bg-tertiary"
                >
                  {EVENT_LABELS[e]}
                </span>
              ))}
            </div>
            {channel.last_error && (
              <p
                className="text-micro text-accent-red mt-0.5 truncate max-w-md"
                title={channel.last_error}
              >
                Last error: {channel.last_error}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 flex-shrink-0">
          <Toggle
            enabled={channel.enabled}
            aria-label={`${channel.enabled ? 'Disable' : 'Enable'} ${channel.name}`}
            onChange={(enabled) => toggle.mutate({ id: channel.id, enabled })}
          />
          {confirming ? (
            <div className="flex items-center gap-1.5">
              <Button
                variant="destructive"
                size="sm"
                loading={del.isPending}
                onClick={() => del.mutate(channel.id, { onSuccess: () => setConfirming(false) })}
              >
                Delete
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          ) : (
            <>
              <button
                onClick={onEdit}
                aria-label={`Edit ${channel.name}`}
                className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
              >
                <Pencil size={15} />
              </button>
              <button
                onClick={() => setConfirming(true)}
                aria-label={`Delete ${channel.name}`}
                className="p-1.5 rounded-md text-text-tertiary hover:text-accent-red hover:bg-accent-red/10 transition-colors duration-150"
              >
                <Trash2 size={15} />
              </button>
            </>
          )}
        </div>
      </div>

      {/* Test row */}
      <div className="flex items-center gap-3 pl-7">
        <Button
          variant="secondary"
          size="sm"
          icon={<Radio size={13} />}
          onClick={runTest}
          loading={test.isPending}
        >
          Test
        </Button>

        {result && (
          <div
            className={`flex items-center gap-1.5 text-sm font-medium ${
              result.ok ? 'text-accent-green' : 'text-accent-red'
            }`}
          >
            {result.ok ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
            {result.ok ? (
              <span>Sent — check the channel</span>
            ) : (
              <span className="max-w-md truncate" title={result.detail ?? undefined}>
                {result.detail ?? 'Test failed'}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export const NotificationsSection: React.FC = () => {
  const { data: channels, isLoading, isError, error, refetch } = useNotifications();
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<NotificationConfig | null>(null);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (n: NotificationConfig) => {
    setEditing(n);
    setEditorOpen(true);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div className="px-1">
          <h2 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
            Notifications
          </h2>
          <p className="text-sm text-text-tertiary mt-1 max-w-xl leading-relaxed">
            Channels PageTurnarr fans out to on grab, import, and failure. Add a Discord webhook,
            email, Telegram bot, or a plain webhook — then Test to confirm delivery.
          </p>
        </div>
        <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
          Add channel
        </Button>
      </div>

      {isLoading ? (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="flex items-center gap-3 px-4 py-3.5">
              <Skeleton className="w-4 h-4 rounded" />
              <div className="flex flex-col gap-2 flex-1">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-3 w-72" />
              </div>
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="bg-bg-secondary rounded-md border border-accent-red/30 px-5 py-6 flex flex-col items-center gap-3 text-center">
          <AlertCircle size={22} className="text-accent-red" />
          <p className="text-sm text-text-secondary">
            Couldn't load notification channels.
            <span className="block text-xs text-text-tertiary mt-1">
              {errorMessage(error, 'Backend unreachable')}
            </span>
          </p>
          <Button variant="secondary" size="sm" onClick={() => refetch()}>
            Retry
          </Button>
        </div>
      ) : !channels || channels.length === 0 ? (
        <div className="bg-bg-secondary rounded-md border border-border px-5 py-10 flex flex-col items-center gap-3 text-center">
          <Bell size={26} className="text-text-tertiary opacity-40" />
          <p className="text-sm text-text-secondary">No notification channels yet.</p>
          <p className="text-xs text-text-tertiary max-w-sm">
            Add a channel to get pinged when a book is grabbed, imported, or fails. Discord, email,
            Telegram, and generic webhooks are supported.
          </p>
          <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
            Add channel
          </Button>
        </div>
      ) : (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {channels.map((n) => (
            <NotificationRow key={n.id} channel={n} onEdit={() => openEdit(n)} />
          ))}
        </div>
      )}

      {editorOpen && (
        <NotificationEditor
          isOpen={editorOpen}
          onClose={() => setEditorOpen(false)}
          channel={editing}
        />
      )}
    </div>
  );
};

export default NotificationsSection;
