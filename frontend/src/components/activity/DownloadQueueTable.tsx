import React from 'react';
import { X, Ban, Inbox, AlertTriangle } from 'lucide-react';
import { Skeleton } from '../shared/Skeleton';
import { Table } from '../shared/Table';
import { Cover } from '../shared/Cover';
import { ProtocolBadge } from '../shared/ProtocolBadge';
import {
  useActiveDownloads,
  useRemoveDownload,
  useBlocklistDownload,
  type ActivityDownload,
} from './useActivityData';
import {
  ProgressBar,
  DownloadStatusBadge,
  TypePill,
} from './downloadFormat';
import { formatBytes, formatEta, formatSpeed } from './downloadFormatUtils';

const cleanTitle = (t: string) => t.replace(/\.(epub|azw3|mobi|m4b|mp3|zip)$/i, '');

/** Shared grid template so header + rows stay column-aligned. */
const GRID =
  '40px minmax(0,2.4fr) minmax(0,1fr) 80px minmax(150px,1.5fr) 64px 120px 72px';

const Head: React.FC = () => (
  <Table.Header template={GRID}>
    <Table.HeaderCell />
    <Table.HeaderCell>Title</Table.HeaderCell>
    <Table.HeaderCell>Indexer</Table.HeaderCell>
    <Table.HeaderCell align="right">Size</Table.HeaderCell>
    <Table.HeaderCell>Progress</Table.HeaderCell>
    <Table.HeaderCell align="right">ETA</Table.HeaderCell>
    <Table.HeaderCell>Status</Table.HeaderCell>
    <Table.HeaderCell align="right">Actions</Table.HeaderCell>
  </Table.Header>
);

const QueueRow: React.FC<{
  item: ActivityDownload;
  onRemove: (id: number) => void;
  onBlocklist: (item: ActivityDownload) => void;
  busy: boolean;
}> = ({ item, onRemove, onBlocklist, busy }) => {
  const speed = formatSpeed(item.download_speed);
  const cover = (item as ActivityDownload & { cover_url?: string }).cover_url;

  return (
    <Table.Row template={GRID} busy={busy}>
      <Table.Cell>
        <Cover src={cover} alt={item.title} kind={item.type === 'audiobook' ? 'audio' : 'book'} />
      </Table.Cell>

      {/* Title + type tag */}
      <Table.Cell>
        <div className="flex items-center gap-2 min-w-0">
          <TypePill type={item.type} />
          <ProtocolBadge protocol={item.protocol} />
          <span className="text-card-title font-medium text-text-primary truncate" title={item.title}>
            {cleanTitle(item.title)}
          </span>
        </div>
      </Table.Cell>

      {/* Indexer / source */}
      <Table.Cell>
        <div className="flex flex-col gap-0.5 min-w-0">
          <span className="text-sm text-text-secondary truncate block" title={item.indexer || undefined}>
            {item.indexer || '—'}
          </span>
          {item.protocol === 'torrent' && item.ratio != null && (
            <span className="text-micro text-text-tertiary tabular-nums">Ratio {item.ratio.toFixed(2)}</span>
          )}
        </div>
      </Table.Cell>

      {/* Size */}
      <Table.Cell align="right">
        <span className="text-sm text-text-secondary tabular-nums whitespace-nowrap">
          {formatBytes(item.size_bytes)}
        </span>
      </Table.Cell>

      {/* Progress + live speed */}
      <Table.Cell>
        <div className="flex flex-col gap-1 min-w-0">
          <ProgressBar progress={item.progress} status={item.status} />
          {item.status === 'downloading' && speed && (
            <span className="text-micro text-text-tertiary tabular-nums leading-none">{speed}</span>
          )}
        </div>
      </Table.Cell>

      {/* ETA */}
      <Table.Cell align="right">
        <span className="text-sm text-text-secondary tabular-nums whitespace-nowrap">
          {item.status === 'downloading' ? formatEta(item.eta_seconds) : '—'}
        </span>
      </Table.Cell>

      {/* Status */}
      <Table.Cell>
        <DownloadStatusBadge status={item.status} />
      </Table.Cell>

      {/* Actions: remove + blocklist */}
      <Table.Cell>
        <div className="flex items-center justify-end gap-0.5">
          <button
            onClick={() => onRemove(item.id)}
            title="Remove from queue"
            aria-label="Remove from queue"
            className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
          >
            <X size={15} />
          </button>
          <button
            onClick={() => onBlocklist(item)}
            title="Blocklist this release (never grab again)"
            aria-label="Blocklist this release"
            className="p-1.5 rounded-md text-text-tertiary hover:text-accent-red hover:bg-accent-red/10 transition-colors duration-150"
          >
            <Ban size={15} />
          </button>
        </div>
      </Table.Cell>
    </Table.Row>
  );
};

const EmptyState: React.FC<{
  icon: React.ReactNode;
  title: string;
  hint: string;
  tone?: 'neutral' | 'error';
}> = ({ icon, title, hint, tone = 'neutral' }) => (
  <div
    className={`rounded-lg border py-16 text-center ${
      tone === 'error' ? 'border-accent-red/30 bg-accent-red/5' : 'border-border bg-bg-secondary'
    }`}
  >
    <div className={`mx-auto mb-3 flex justify-center ${tone === 'error' ? 'text-accent-red' : 'text-text-tertiary opacity-40'}`}>
      {icon}
    </div>
    <p className={`text-sm font-medium ${tone === 'error' ? 'text-accent-red' : 'text-text-secondary'}`}>{title}</p>
    <p className="text-xs text-text-tertiary mt-1">{hint}</p>
  </div>
);

export const DownloadQueueTable: React.FC = () => {
  const { data, isLoading, isError, isFetching } = useActiveDownloads();
  const removeMut = useRemoveDownload();
  const blocklistMut = useBlocklistDownload();

  const handleBlocklist = (item: ActivityDownload) => {
    const ok = window.confirm(
      `Blocklist "${cleanTitle(item.title)}"?\n\nThis release will be scored out of all future searches and removed from the queue.`,
    );
    if (ok) blocklistMut.mutate({ id: item.id, title: item.title });
  };

  const pendingId =
    (removeMut.isPending ? removeMut.variables : undefined) ??
    (blocklistMut.isPending ? blocklistMut.variables?.id : undefined);

  // --- Loading: real skeleton rows, header visible so layout doesn't jump ---
  if (isLoading) {
    return (
      <Table.Root>
        <Head />
        {Array.from({ length: 4 }).map((_, i) => (
          <Table.Row key={i} template={GRID}>
            <Table.Cell>
              <Skeleton className="w-10 h-14 rounded-[3px]" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-44" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-20" />
            </Table.Cell>
            <Table.Cell align="right">
              <Skeleton className="h-4 w-12 ml-auto" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-1 w-full" />
            </Table.Cell>
            <Table.Cell align="right">
              <Skeleton className="h-4 w-10 ml-auto" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-24" />
            </Table.Cell>
            <Table.Cell align="right">
              <Skeleton className="h-4 w-12 ml-auto" />
            </Table.Cell>
          </Table.Row>
        ))}
      </Table.Root>
    );
  }

  if (isError) {
    return (
      <EmptyState
        tone="error"
        icon={<AlertTriangle size={34} />}
        title="Couldn't reach the download service"
        hint="The queue is unavailable right now. It'll reconnect automatically."
      />
    );
  }

  const items = data ?? [];

  if (items.length === 0) {
    return (
      <EmptyState
        icon={<Inbox size={36} />}
        title="Nothing downloading"
        hint="Grabs you start will show up here with live progress."
      />
    );
  }

  return (
    <Table.Root className={isFetching ? 'opacity-95' : ''}>
      <Head />
      {items.map((item) => (
        <QueueRow
          key={item.id}
          item={item}
          onRemove={removeMut.mutate}
          onBlocklist={handleBlocklist}
          busy={pendingId === item.id}
        />
      ))}
    </Table.Root>
  );
};

export default DownloadQueueTable;
