import React, { useState } from 'react';
import { clsx } from 'clsx';
import { usePageHeader } from '../components/layout/LayoutContext';
import { DownloadQueueTable } from '../components/activity/DownloadQueueTable';
import { DownloadHistoryTable } from '../components/activity/DownloadHistoryTable';
import { useActiveDownloads } from '../components/activity/useActivityData';

type Tab = 'queue' | 'history';

const TabButton: React.FC<{
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
  count?: number;
}> = ({ active, onClick, children, count }) => (
  <button
    onClick={onClick}
    className={clsx(
      'relative inline-flex items-center gap-2 px-1 pb-3 -mb-px text-sm font-medium transition-colors',
      active
        ? 'text-text-primary border-b-2 border-accent'
        : 'text-text-tertiary border-b-2 border-transparent hover:text-text-secondary',
    )}
  >
    {children}
    {count !== undefined && count > 0 && (
      <span
        className={clsx(
          'text-micro font-semibold px-1.5 py-0.5 rounded tabular-nums',
          active ? 'bg-accent/15 text-accent' : 'bg-bg-elevated text-text-tertiary',
        )}
      >
        {count}
      </span>
    )}
  </button>
);

export const Activity: React.FC = () => {
  const [tab, setTab] = useState<Tab>('queue');
  // Live queue count drives the badge on the Queue tab even while History is open.
  const { data: active } = useActiveDownloads();
  const activeCount = active?.length ?? 0;

  const subtitle = activeCount > 0 ? `${activeCount} in progress` : 'Download queue & history';

  usePageHeader({ title: 'Activity', subtitle }, [activeCount]);

  return (
    <div className="p-6 flex flex-col gap-5">
      {/* Tab switch */}
      <div className="flex items-center gap-6 border-b border-border">
        <TabButton active={tab === 'queue'} onClick={() => setTab('queue')} count={activeCount}>
          Queue
        </TabButton>
        <TabButton active={tab === 'history'} onClick={() => setTab('history')}>
          History
        </TabButton>
      </div>

      {tab === 'queue' ? <DownloadQueueTable /> : <DownloadHistoryTable />}
    </div>
  );
};

export default Activity;
