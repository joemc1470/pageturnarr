import React, { useState } from 'react';
import { clsx } from 'clsx';
import { CheckCircle2, Loader2 } from 'lucide-react';
import { SettingsGroup } from './SettingsLayout';
import { Input } from '../shared/Input';
import { Select } from '../shared/Select';
import { Button } from '../shared/Button';
import { Skeleton } from '../shared/Skeleton';
import { errorMessage } from '../../utils/errorMessage';
import {
  useTorrentSettings,
  useUpdateSetting,
  PROTOCOL_PREFERENCES,
  type ProtocolPreference,
  type SettingRecord,
} from '../../hooks/useTorrentSettings';

const PROTOCOL_LABELS: Record<ProtocolPreference, string> = {
  'prefer-usenet': 'Prefer Usenet',
  'prefer-torrent': 'Prefer Torrent',
  'usenet-only': 'Usenet only',
  'torrent-only': 'Torrent only',
};

type TextKey =
  | 'qbittorrent_url'
  | 'qbittorrent_username'
  | 'qbittorrent_category'
  | 'deluge_url';

function serverValue(settings: SettingRecord[] | undefined, key: string): string {
  return settings?.find((s) => s.key === key)?.value ?? '';
}

/**
 * qBittorrent client config + protocol preference. Unlike the SABnzbd fields
 * in the General tab (env-configured, read-only), these are stored via the
 * generic /settings key-value store, so they're editable here with a real
 * save flow.
 *
 * Fields are derived from the fetched settings with a local edits overlay
 * (mirrors the `profileOverride` pattern in MediaDetail) rather than an
 * effect-hydrated useState, so there's no server->local sync effect at all.
 */
export const TorrentSettingsSection: React.FC = () => {
  const { data: settings, isLoading, isError } = useTorrentSettings();
  const update = useUpdateSetting();

  const [edits, setEdits] = useState<Partial<Record<TextKey, string>>>({});
  const [password, setPassword] = useState('');
  const [delugePassword, setDelugePassword] = useState('');
  const [delugeSaving, setDelugeSaving] = useState(false);
  const [delugeStatus, setDelugeStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [protocolEdit, setProtocolEdit] = useState<ProtocolPreference | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveStatus, setSaveStatus] = useState<{ ok: boolean; message: string } | null>(null);
  const [protocolSaving, setProtocolSaving] = useState(false);
  const [protocolSaved, setProtocolSaved] = useState(false);

  const fieldValue = (key: TextKey, fallback = ''): string =>
    edits[key] ?? (serverValue(settings, key) || fallback);

  const url = fieldValue('qbittorrent_url');
  const username = fieldValue('qbittorrent_username');
  const category = fieldValue('qbittorrent_category', 'pageturnarr');
  const passwordSet = Boolean(serverValue(settings, 'qbittorrent_password'));
  const delugeUrl = fieldValue('deluge_url');
  const delugePasswordSet = Boolean(serverValue(settings, 'deluge_password'));

  const serverProtocol = serverValue(settings, 'protocol_preference');
  const protocol: ProtocolPreference =
    protocolEdit ??
    ((PROTOCOL_PREFERENCES as readonly string[]).includes(serverProtocol)
      ? (serverProtocol as ProtocolPreference)
      : 'prefer-usenet');

  const handleSave = async () => {
    setSaving(true);
    setSaveStatus(null);
    try {
      const updates: { key: string; value: string }[] = [
        { key: 'qbittorrent_url', value: url },
        { key: 'qbittorrent_username', value: username },
        { key: 'qbittorrent_category', value: category },
      ];
      // Never overwrite a stored password with an empty value on save.
      if (password) updates.push({ key: 'qbittorrent_password', value: password });
      await Promise.all(updates.map((u) => update.mutateAsync(u)));
      setPassword('');
      setSaveStatus({ ok: true, message: 'Saved' });
    } catch (e: unknown) {
      setSaveStatus({ ok: false, message: errorMessage(e, 'Save failed') });
    } finally {
      setSaving(false);
    }
  };

  const handleDelugeSave = async () => {
    setDelugeSaving(true);
    setDelugeStatus(null);
    try {
      const updates: { key: string; value: string }[] = [
        { key: 'deluge_url', value: delugeUrl },
      ];
      // Never overwrite a stored password with an empty value on save.
      if (delugePassword) updates.push({ key: 'deluge_password', value: delugePassword });
      await Promise.all(updates.map((u) => update.mutateAsync(u)));
      setDelugePassword('');
      setDelugeStatus({ ok: true, message: 'Saved' });
    } catch (e: unknown) {
      setDelugeStatus({ ok: false, message: errorMessage(e, 'Save failed') });
    } finally {
      setDelugeSaving(false);
    }
  };

  const handleProtocolChange = async (value: ProtocolPreference) => {
    setProtocolEdit(value);
    setProtocolSaving(true);
    setProtocolSaved(false);
    try {
      await update.mutateAsync({ key: 'protocol_preference', value });
      setProtocolSaved(true);
    } finally {
      setProtocolSaving(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex flex-col gap-2">
        <Skeleton className="h-3 w-32 mb-1 ml-1" />
        <div className="bg-bg-secondary rounded-md border border-border overflow-hidden divide-y divide-border">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="flex items-center justify-between px-4 py-3.5 gap-4">
              <div className="flex flex-col gap-1.5 min-w-0">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-3 w-64" />
              </div>
              <Skeleton className="h-9 w-56 rounded-md flex-shrink-0" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (isError) {
    return (
      <div className="rounded-md border border-accent-red/30 bg-accent-red/5 px-4 py-6 text-center text-sm text-accent-red">
        Failed to load torrent settings from backend.
      </div>
    );
  }

  return (
    <>
      <SettingsGroup
        title="qBittorrent"
        description="Torrent client PageTurnarr hands torrent grabs off to."
        items={[
          {
            label: 'URL',
            description: 'The URL to your qBittorrent WebUI',
            control: (
              <Input
                value={url}
                onChange={(e) => setEdits((prev) => ({ ...prev, qbittorrent_url: e.target.value }))}
                placeholder="http://localhost:8080"
                className="w-64"
              />
            ),
          },
          {
            label: 'Username',
            control: (
              <Input
                value={username}
                onChange={(e) => setEdits((prev) => ({ ...prev, qbittorrent_username: e.target.value }))}
                className="w-64"
              />
            ),
          },
          {
            label: 'Password',
            description: passwordSet ? 'Set — leave blank to keep the current password' : 'Not set',
            control: (
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={passwordSet ? '••••••••' : ''}
                className="w-64"
              />
            ),
          },
          {
            label: 'Category',
            description: 'The qBittorrent category grabs are labeled with',
            control: (
              <Input
                value={category}
                onChange={(e) => setEdits((prev) => ({ ...prev, qbittorrent_category: e.target.value }))}
                placeholder="pageturnarr"
                className="w-64"
              />
            ),
          },
          {
            label: 'Save',
            control: (
              <div className="flex items-center gap-3">
                {saveStatus && (
                  <span
                    className={clsx(
                      'text-sm font-medium max-w-xs text-right',
                      saveStatus.ok ? 'text-accent-green' : 'text-accent-red'
                    )}
                  >
                    {saveStatus.message}
                  </span>
                )}
                <Button variant="primary" size="sm" onClick={handleSave} loading={saving}>
                  Save
                </Button>
              </div>
            ),
          },
        ]}
      />

      <SettingsGroup
        title="Deluge"
        description="Alternative torrent client. When both clients are configured, qBittorrent is used for new grabs."
        items={[
          {
            label: 'URL',
            description: 'The URL to your Deluge WebUI',
            control: (
              <Input
                value={delugeUrl}
                onChange={(e) => setEdits((prev) => ({ ...prev, deluge_url: e.target.value }))}
                placeholder="http://localhost:8112"
                className="w-64"
              />
            ),
          },
          {
            label: 'Password',
            description: delugePasswordSet
              ? 'Set — leave blank to keep the current password'
              : 'Not set — Deluge is enabled by setting its WebUI password',
            control: (
              <Input
                type="password"
                value={delugePassword}
                onChange={(e) => setDelugePassword(e.target.value)}
                placeholder={delugePasswordSet ? '••••••••' : ''}
                className="w-64"
              />
            ),
          },
          {
            label: 'Save',
            control: (
              <div className="flex items-center gap-3">
                {delugeStatus && (
                  <span
                    className={clsx(
                      'text-sm font-medium max-w-xs text-right',
                      delugeStatus.ok ? 'text-accent-green' : 'text-accent-red'
                    )}
                  >
                    {delugeStatus.message}
                  </span>
                )}
                <Button variant="primary" size="sm" onClick={handleDelugeSave} loading={delugeSaving}>
                  Save
                </Button>
              </div>
            ),
          },
        ]}
      />

      <SettingsGroup
        title="Search Preferences"
        items={[
          {
            label: 'Protocol preference',
            description: 'Which release type wins when both are available',
            control: (
              <div className="flex items-center gap-2">
                {protocolSaving && <Loader2 size={14} className="animate-spin text-text-tertiary" />}
                {protocolSaved && !protocolSaving && (
                  <CheckCircle2 size={14} className="text-accent-green" />
                )}
                <Select
                  className="w-48"
                  value={protocol}
                  onChange={(e) => handleProtocolChange(e.target.value as ProtocolPreference)}
                >
                  {PROTOCOL_PREFERENCES.map((p) => (
                    <option key={p} value={p}>
                      {PROTOCOL_LABELS[p]}
                    </option>
                  ))}
                </Select>
              </div>
            ),
          },
        ]}
      />
    </>
  );
};

export default TorrentSettingsSection;
