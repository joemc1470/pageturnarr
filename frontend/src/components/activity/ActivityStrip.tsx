import React from 'react';
import { Link } from 'react-router-dom';
import { Loader2, CheckCircle2, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useDownloads } from '../../hooks/useDownloads';

/**
 * Compact, always-visible activity bar. Shows at the top of pages
 * where Joe is actively grabbing books so he sees feedback that the
 * click did something (the toast vanishes too fast on its own).
 *
 *  - 0 active + no recent imports → renders nothing.
 *  - >=1 active → blue strip with the in-flight titles.
 *  - >=1 imported in the last 30 min → green strip "Just imported …".
 */
const RECENT_IMPORT_WINDOW_MS = 30 * 60 * 1000;

export const ActivityStrip: React.FC = () => {
  const { data: downloads = [] } = useDownloads();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const active = downloads.filter(
    (d) => d.status === 'downloading' || d.status === 'importing' || d.status === 'queued'
  );
  const recentImported = downloads.filter((d) => {
    if (d.status !== 'imported' && d.status !== 'completed') return false;
    if (!d.updated_at) return false;
    return now - new Date(d.updated_at).getTime() < RECENT_IMPORT_WINDOW_MS;
  });
  const recentFailed = downloads.filter((d) => {
    if (d.status !== 'failed') return false;
    if (!d.updated_at) return false;
    return now - new Date(d.updated_at).getTime() < RECENT_IMPORT_WINDOW_MS;
  });

  if (active.length === 0 && recentImported.length === 0 && recentFailed.length === 0) {
    return null;
  }

  return (
    <div className="mx-6 mt-3 flex flex-col gap-2">
      {active.length > 0 && (
        <Link
          to="/activity"
          className="flex items-center gap-3 px-4 py-2 rounded-lg bg-[var(--accent)]/10 border border-[var(--accent)]/30 text-sm hover:bg-[var(--accent)]/15 transition-colors"
        >
          <Loader2 size={14} className="animate-spin text-[var(--accent)] flex-shrink-0" />
          <span className="font-medium text-[var(--text-primary)]">
            {active.length} downloading
          </span>
          <span className="text-[var(--text-tertiary)] truncate flex-1">
            {active
              .slice(0, 3)
              .map((d) => d.title.replace(/\.(epub|azw3|mobi)$/i, ''))
              .join(' · ')}
            {active.length > 3 && ` … +${active.length - 3} more`}
          </span>
          <span className="text-[10px] text-[var(--accent)] flex-shrink-0">View Activity →</span>
        </Link>
      )}

      {recentImported.length > 0 && (
        <Link
          to="/activity"
          className="flex items-center gap-3 px-4 py-2 rounded-lg bg-[var(--accent-green)]/10 border border-[var(--accent-green)]/30 text-sm hover:bg-[var(--accent-green)]/15 transition-colors"
        >
          <CheckCircle2 size={14} className="text-[var(--accent-green)] flex-shrink-0" />
          <span className="font-medium text-[var(--text-primary)]">
            {recentImported.length} just imported
          </span>
          <span className="text-[var(--text-tertiary)] truncate flex-1">
            {recentImported
              .slice(0, 3)
              .map((d) => d.title.replace(/\.(epub|azw3|mobi)$/i, ''))
              .join(' · ')}
          </span>
        </Link>
      )}

      {recentFailed.length > 0 && (
        <Link
          to="/activity"
          className="flex items-center gap-3 px-4 py-2 rounded-lg bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/30 text-sm hover:bg-[var(--accent-red)]/15 transition-colors"
        >
          <XCircle size={14} className="text-[var(--accent-red)] flex-shrink-0" />
          <span className="font-medium text-[var(--text-primary)]">
            {recentFailed.length} failed
          </span>
          <span className="text-[var(--text-tertiary)] truncate flex-1">
            {recentFailed.slice(0, 2).map((d) => d.title).join(' · ')}
          </span>
          <span className="text-[10px] text-[var(--accent-red)] flex-shrink-0">Review →</span>
        </Link>
      )}
    </div>
  );
};

export default ActivityStrip;
