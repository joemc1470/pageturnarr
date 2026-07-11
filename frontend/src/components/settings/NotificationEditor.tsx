import React, { useState } from 'react';
import { errorDetail } from '../../utils/errorMessage';
import { clsx } from 'clsx';
import { AlertCircle, MessageSquare, Mail, Send, Webhook } from 'lucide-react';
import { Modal } from '../shared/Modal';
import { Button } from '../shared/Button';
import { Input } from '../shared/Input';
import { Toggle } from './SettingsLayout';
import {
  useCreateNotification,
  useUpdateNotification,
  CHANNEL_FIELDS,
  TYPE_LABELS,
  ALL_EVENTS,
  EVENT_LABELS,
  type NotificationConfig,
  type NotificationFormValues,
  type NotificationType,
  type NotificationEvent,
} from '../../hooks/useNotifications';

interface EditorProps {
  isOpen: boolean;
  onClose: () => void;
  /** null/undefined => add mode. */
  channel?: NotificationConfig | null;
}

const TYPE_ICON: Record<NotificationType, React.ReactNode> = {
  discord: <MessageSquare size={15} />,
  email: <Mail size={15} />,
  telegram: <Send size={15} />,
  webhook: <Webhook size={15} />,
};

const DEFAULTS: NotificationFormValues = {
  name: '',
  type: 'discord',
  enabled: true,
  config: {},
  events: [...ALL_EVENTS],
};

function valuesFrom(n: NotificationConfig): NotificationFormValues {
  return {
    name: n.name,
    type: n.type,
    enabled: n.enabled,
    config: { ...n.config },
    events: n.events.length ? [...n.events] : [...ALL_EVENTS],
  };
}

const FieldRow: React.FC<{ label: string; hint?: string; children: React.ReactNode }> = ({
  label,
  hint,
  children,
}) => (
  <div className="flex items-center justify-between gap-4 px-4 py-3.5">
    <div className="flex flex-col gap-0.5 min-w-0">
      <p className="text-card-title font-medium text-text-primary">{label}</p>
      {hint && <p className="text-sm text-text-tertiary leading-relaxed">{hint}</p>}
    </div>
    <div className="flex-shrink-0">{children}</div>
  </div>
);

export const NotificationEditor: React.FC<EditorProps> = ({ isOpen, onClose, channel }) => {
  const editing = !!channel;
  const createMut = useCreateNotification();
  const updateMut = useUpdateNotification();
  const saving = createMut.isPending || updateMut.isPending;
  const error = createMut.error || updateMut.error;

  const [v, setV] = useState<NotificationFormValues>(channel ? valuesFrom(channel) : DEFAULTS);
  const set = <K extends keyof NotificationFormValues>(key: K, value: NotificationFormValues[K]) =>
    setV((prev) => ({ ...prev, [key]: value }));
  const setConfig = (key: string, value: string) =>
    setV((prev) => ({ ...prev, config: { ...prev.config, [key]: value } }));

  const fields = CHANNEL_FIELDS[v.type];
  const nameInvalid = v.name.trim().length === 0;
  const missingRequired = fields.some((f) => f.required && !(v.config[f.key] ?? '').trim());
  const noEvents = v.events.length === 0;
  const invalid = nameInvalid || missingRequired || noEvents;

  const toggleEvent = (e: NotificationEvent) => {
    set('events', v.events.includes(e) ? v.events.filter((x) => x !== e) : [...v.events, e]);
  };

  const handleSave = async () => {
    if (invalid) return;
    const cleanedConfig: Record<string, string> = {};
    for (const f of fields) {
      const val = (v.config[f.key] ?? '').trim();
      if (val) cleanedConfig[f.key] = val;
    }
    // Keep events in canonical order so the row reads consistently.
    const orderedEvents = ALL_EVENTS.filter((e) => v.events.includes(e));
    const payload: NotificationFormValues = {
      ...v,
      name: v.name.trim(),
      config: cleanedConfig,
      events: orderedEvents,
    };
    try {
      if (editing && channel) {
        await updateMut.mutateAsync({ id: channel.id, values: payload });
      } else {
        await createMut.mutateAsync(payload);
      }
      onClose();
    } catch {
      /* surfaced below */
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      width="max-w-xl"
      title={editing ? `Edit channel · ${channel?.name}` : 'Add notification channel'}
    >
      <div className="flex flex-col gap-5">
        {/* Channel type — segmented. Locked on edit (changes the config shape). */}
        <div>
          <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary">
            Type
          </span>
          <div className="mt-1.5 inline-flex w-full items-center rounded-md border border-border-strong overflow-hidden">
            {(Object.keys(CHANNEL_FIELDS) as NotificationType[]).map((k, i) => (
              <button
                key={k}
                type="button"
                disabled={editing}
                onClick={() => set('type', k)}
                className={clsx(
                  'flex-1 inline-flex items-center justify-center gap-2 h-9 px-2 text-sm font-medium transition-colors duration-150',
                  i > 0 && 'border-l border-border-strong',
                  v.type === k
                    ? 'bg-bg-elevated text-text-primary'
                    : 'text-text-secondary hover:text-text-primary hover:bg-bg-tertiary',
                  editing && 'opacity-60 cursor-not-allowed'
                )}
              >
                {TYPE_ICON[k]}
                <span className="truncate">{TYPE_LABELS[k]}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          <FieldRow label="Name" hint="A label you'll recognise in the channel list">
            <Input
              className="w-56"
              placeholder={`My ${TYPE_LABELS[v.type]}`}
              value={v.name}
              onChange={(e) => set('name', e.target.value)}
            />
          </FieldRow>

          {/* Dynamic config fields for the chosen type */}
          {fields.map((f) => (
            <FieldRow key={f.key} label={f.label} hint={f.hint}>
              <Input
                className="w-56"
                type={f.secret ? 'password' : 'text'}
                placeholder={f.placeholder}
                value={v.config[f.key] ?? ''}
                onChange={(e) => setConfig(f.key, e.target.value)}
              />
            </FieldRow>
          ))}

          <FieldRow label="Events" hint="Which events fire this channel">
            <div className="flex items-center gap-2">
              {ALL_EVENTS.map((e) => {
                const on = v.events.includes(e);
                return (
                  <button
                    key={e}
                    type="button"
                    onClick={() => toggleEvent(e)}
                    aria-pressed={on}
                    className={clsx(
                      'inline-flex items-center h-8 px-3 rounded-md text-sm font-medium transition-colors duration-150 border',
                      on
                        ? 'bg-accent/10 border-accent/40 text-accent'
                        : 'bg-transparent border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
                    )}
                  >
                    {EVENT_LABELS[e]}
                  </button>
                );
              })}
            </div>
          </FieldRow>

          <FieldRow label="Enabled" hint="Off keeps the channel but stops delivery">
            <Toggle enabled={v.enabled} onChange={(b) => set('enabled', b)} />
          </FieldRow>
        </div>

        {noEvents && (
          <p className="text-sm text-accent-orange">Pick at least one event to fire this channel.</p>
        )}

        {error && (
          <div className="flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-4 py-3 text-sm text-accent-red">
            <AlertCircle size={15} className="flex-shrink-0" />
            {errorDetail(error, 'Save failed')}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={handleSave}
            loading={saving}
            disabled={invalid || saving}
          >
            {editing ? 'Save changes' : 'Add channel'}
          </Button>
        </div>
      </div>
    </Modal>
  );
};

export default NotificationEditor;
