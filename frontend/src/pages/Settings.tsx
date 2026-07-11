import React, { useEffect, useState } from 'react';
import { clsx } from 'clsx';
import { SlidersHorizontal, Server, Layers, Rss, Bell } from 'lucide-react';
import { SettingsLayout } from '../components/settings/SettingsLayout';
import { IndexersSection } from '../components/settings/IndexersSection';
import { QualityProfilesSection } from '../components/settings/QualityProfilesSection';
import { ImportListsSection } from '../components/settings/ImportListsSection';
import { NotificationsSection } from '../components/settings/NotificationsSection';
import { TorrentSettingsSection } from '../components/settings/TorrentSettingsSection';
import { usePageHeader } from '../components/layout/LayoutContext';
import { Input } from '../components/shared/Input';
import { Button } from '../components/shared/Button';
import { Skeleton } from '../components/shared/Skeleton';
import { StatusDot, BoolStatus } from '../components/settings/StatusDot';
import api from '../api/client';
import { errorMessage } from '../utils/errorMessage';
import { setApiKey as storeApiKey } from '../api/authKey';

type SettingsTab = 'general' | 'indexers' | 'profiles' | 'import-lists' | 'notifications';

const TABS: { id: SettingsTab; label: string; icon: React.ReactNode }[] = [
  { id: 'general', label: 'General', icon: <SlidersHorizontal size={15} /> },
  { id: 'indexers', label: 'Indexers', icon: <Server size={15} /> },
  { id: 'profiles', label: 'Quality Profiles', icon: <Layers size={15} /> },
  { id: 'import-lists', label: 'Import Lists', icon: <Rss size={15} /> },
  { id: 'notifications', label: 'Notifications', icon: <Bell size={15} /> },
];

const TabButton: React.FC<{
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  children: React.ReactNode;
}> = ({ active, onClick, icon, children }) => (
  <button
    onClick={onClick}
    className={clsx(
      'relative inline-flex items-center gap-2 px-1 pb-3 -mb-px text-sm font-medium transition-colors duration-150',
      active
        ? 'text-text-primary border-b-2 border-accent'
        : 'text-text-tertiary border-b-2 border-transparent hover:text-text-secondary'
    )}
  >
    {icon}
    {children}
  </button>
);

interface SystemConfig {
  app_name: string;
  library: { books_root: string; audiobooks_root: string };
  download_clients: {
    sabnzbd_url: string;
    sabnzbd_api_key_masked: string;
    deluge_url: string;
    deluge_password_set: boolean;
  };
  media_servers: {
    plex_url: string;
    plex_token_masked: string;
    audiobookshelf_url: string;
    audiobookshelf_token_masked: string;
  };
  indexers: {
    count: number;
    nzbgeek_url: string;
    nzbgeek_api_key_masked: string;
    nzbplanet_url: string;
    nzbplanet_api_key_masked: string;
  };
  postprocess: { enabled: boolean; calibre_path: string };
  scheduler: { search_interval_hours: number; import_interval_minutes: number };
  // Set via env at startup. Optional because older backends omit it from
  // the /system/config payload — when absent we show "unknown" rather than
  // fabricating an on/off state.
  auto_download_wanted?: boolean;
  kindle?: {
    enabled: boolean;
    email: string;
    format: string;
    smtp_host: string;
    smtp_port: number;
    smtp_from: string;
    smtp_use_tls: boolean;
    smtp_password_set: boolean;
    configured: boolean;
  };
}

export const Settings: React.FC = () => {
  const [config, setConfig] = useState<SystemConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [kindleTestStatus, setKindleTestStatus] = useState<{ ok: boolean; message: string } | null>(
    null
  );
  const [kindleTesting, setKindleTesting] = useState(false);
  const [tab, setTab] = useState<SettingsTab>('general');
  const [apiKey, setApiKeyValue] = useState<string | null>(null);
  const [apiKeyVisible, setApiKeyVisible] = useState(false);
  const [regenerating, setRegenerating] = useState(false);

  useEffect(() => {
    api
      .get('/system/config')
      .then((r) => setConfig(r.data?.data ?? r.data))
      .catch(() => setConfig(null))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    api
      .get('/auth/apikey')
      .then((r) => setApiKeyValue(r.data?.api_key ?? null))
      .catch(() => setApiKeyValue(null));
  }, []);

  const handleRegenerateApiKey = async () => {
    if (
      !window.confirm(
        'Regenerate the API key? Anything using the old key (scripts, SABnzbd webhook URLs) stops working until updated.'
      )
    ) {
      return;
    }
    setRegenerating(true);
    try {
      const res = await api.post('/auth/apikey/regenerate');
      const newKey = res.data?.api_key ?? null;
      setApiKeyValue(newKey);
      if (newKey) {
        // Keep this browser logged in — it just invalidated its own key.
        storeApiKey(newKey);
      }
      setApiKeyVisible(true);
    } finally {
      setRegenerating(false);
    }
  };

  const handleKindleTest = async () => {
    setKindleTesting(true);
    setKindleTestStatus(null);
    try {
      const res = await api.post('/system/kindle/test');
      const data = res.data?.data ?? res.data;
      if (data.ok) {
        setKindleTestStatus({
          ok: true,
          message: `Test sent to ${data.sent_to} — check your Kindle in a few minutes`,
        });
      } else {
        setKindleTestStatus({ ok: false, message: data.error ?? 'Send failed' });
      }
    } catch (e: unknown) {
      setKindleTestStatus({ ok: false, message: errorMessage(e, 'Request failed') });
    } finally {
      setKindleTesting(false);
    }
  };

  const sections = [
    {
      title: 'Security',
      description:
        'Sonarr/Radarr-style API key — required as the X-Api-Key header or ?apikey= query param on every /api/* request (unless PAGETURNARR_AUTH_DISABLED=true).',
      items: [
        {
          label: 'API Key',
          description: 'Regenerating immediately invalidates the old key everywhere it\'s used.',
          control: (
            <div className="flex items-center gap-2">
              <Input
                type={apiKeyVisible ? 'text' : 'password'}
                value={apiKey ?? ''}
                readOnly
                className="w-56"
              />
              <Button variant="secondary" size="sm" onClick={() => setApiKeyVisible((v) => !v)}>
                {apiKeyVisible ? 'Hide' : 'Show'}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={handleRegenerateApiKey}
                loading={regenerating}
              >
                Regenerate
              </Button>
            </div>
          ),
        },
      ],
    },
    {
      title: 'Download Clients',
      description: 'Where grabs are handed off. Configured via env at startup.',
      items: [
        {
          label: 'SABnzbd URL',
          description: 'The URL to your SABnzbd instance (set via env at startup)',
          control: (
            <Input
              value={config?.download_clients.sabnzbd_url ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'SABnzbd API Key',
          control: (
            <Input
              type="text"
              value={config?.download_clients.sabnzbd_api_key_masked ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
      ],
    },
    {
      title: 'Media Servers',
      description: 'PageTurnarr triggers a targeted scan here after every import.',
      items: [
        {
          label: 'Audiobookshelf URL',
          description: 'Pageturnarr triggers a targeted scan here after every import',
          control: (
            <Input
              value={config?.media_servers.audiobookshelf_url ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'Audiobookshelf Token',
          control: (
            <Input
              type="text"
              value={config?.media_servers.audiobookshelf_token_masked ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'Plex URL',
          control: (
            <Input
              value={config?.media_servers.plex_url ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'Plex Token',
          control: (
            <Input
              type="text"
              value={config?.media_servers.plex_token_masked ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
      ],
    },
    {
      title: 'Library',
      description: 'Root folders organized files are moved into.',
      items: [
        {
          label: 'Books root',
          control: (
            <Input
              value={config?.library.books_root ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'Audiobooks root',
          control: (
            <Input
              value={config?.library.audiobooks_root ?? ''}
              readOnly
              className="w-64"
            />
          ),
        },
      ],
    },
    {
      title: 'Automation',
      description: 'Read-only — these are set via env at startup. Restart the backend to change them.',
      items: [
        {
          label: 'Auto-Download Wanted',
          description:
            'Auto-grab the top result for wanted books when the scheduler finds one (auto_download_wanted).',
          control: (
            <BoolStatus value={config?.auto_download_wanted} onLabel="Enabled" offLabel="Disabled" />
          ),
        },
        {
          label: 'Auto-Organize Library',
          description:
            'Rename and move imported files into your library folder (enable_postprocess).',
          control: (
            <BoolStatus value={config?.postprocess.enabled} onLabel="Enabled" offLabel="Disabled" />
          ),
        },
      ],
    },
    {
      title: 'Send to Kindle',
      description: 'Email every imported ebook to your Kindle. Configured via env at startup.',
      items: [
        {
          label: 'Status',
          description:
            config?.kindle?.configured
              ? `Active — every imported ebook will convert to ${config.kindle.format} and email to ${config.kindle.email}`
              : 'Not configured. Set kindle_email + smtp_host + kindle_send_enabled in your .env, then restart the backend.',
          control: config?.kindle?.configured ? (
            <StatusDot tone="ok">Configured</StatusDot>
          ) : (
            <StatusDot tone="off">Disabled</StatusDot>
          ),
        },
        {
          label: 'Kindle email',
          description: 'Your @kindle.com address from Amazon → Manage Your Content → Personal Document Settings',
          control: <Input value={config?.kindle?.email ?? ''} readOnly className="w-64" />,
        },
        {
          label: 'SMTP server',
          control: (
            <Input
              value={
                config?.kindle?.smtp_host
                  ? `${config.kindle.smtp_host}:${config.kindle.smtp_port}${config.kindle.smtp_use_tls ? ' (TLS)' : ''}`
                  : ''
              }
              readOnly
              className="w-64"
            />
          ),
        },
        {
          label: 'Sender (must be on Amazon\'s approved list)',
          control: <Input value={config?.kindle?.smtp_from ?? ''} readOnly className="w-64" />,
        },
        {
          label: 'Test send',
          description: 'Send a small placeholder file to verify SMTP creds + the Amazon approved-sender list.',
          control: (
            <div className="flex items-center gap-3">
              {kindleTestStatus && (
                <span
                  className={clsx(
                    'text-sm font-medium max-w-xs text-right',
                    kindleTestStatus.ok ? 'text-accent-green' : 'text-accent-red'
                  )}
                >
                  {kindleTestStatus.message}
                </span>
              )}
              <Button
                variant="primary"
                size="sm"
                onClick={handleKindleTest}
                loading={kindleTesting}
                disabled={!config?.kindle?.configured || kindleTesting}
              >
                Send Test
              </Button>
            </div>
          ),
        },
      ],
    },
  ];

  usePageHeader({ title: 'Settings', hideSearch: true }, []);

  return (
    <>
      <div className="p-6 max-w-4xl mx-auto flex flex-col gap-6">
        {/* Sub-navigation — underline tabs, matches Activity */}
        <div className="flex items-center gap-6 border-b border-border">
          {TABS.map((t) => (
            <TabButton
              key={t.id}
              active={tab === t.id}
              onClick={() => setTab(t.id)}
              icon={t.icon}
            >
              {t.label}
            </TabButton>
          ))}
        </div>

        {tab === 'general' &&
          (loading ? (
            <div className="flex flex-col gap-8">
              {Array.from({ length: 3 }).map((_, s) => (
                <div key={s} className="flex flex-col gap-2">
                  <Skeleton className="h-3 w-32 mb-1 ml-1" />
                  <div className="bg-bg-secondary rounded-md border border-border overflow-hidden divide-y divide-border">
                    {Array.from({ length: 2 }).map((_, i) => (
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
              ))}
            </div>
          ) : !config ? (
            <div className="rounded-md border border-accent-red/30 bg-accent-red/5 px-4 py-6 text-center text-sm text-accent-red">
              Failed to load system config from backend.
            </div>
          ) : (
            <>
              <SettingsLayout sections={sections} />
              <TorrentSettingsSection />
            </>
          ))}

        {tab === 'indexers' && <IndexersSection />}

        {tab === 'profiles' && <QualityProfilesSection />}

        {tab === 'import-lists' && <ImportListsSection />}

        {tab === 'notifications' && <NotificationsSection />}
      </div>
    </>
  );
};

export default Settings;
