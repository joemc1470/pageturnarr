import React from 'react';
import { History as HistoryIcon, AlertTriangle } from 'lucide-react';
import { Skeleton } from '../shared/Skeleton';
import { Table } from '../shared/Table';
import { Cover } from '../shared/Cover';
import { ProtocolBadge } from '../shared/ProtocolBadge';
import { useDownloadHistory, type ActivityDownload } from './useActivityData';
import {
  DownloadStatusBadge,
  TypePill,
} from './downloadFormat';
import { formatBytes, formatRelativeTime } from './downloadFormatUtils';

const cleanTitle = (t: string) => t.replace(/\.(epub|azw3|mobi|m4b|mp3|zip)$/i, '');

const GRID = '40px minmax(0,2.6fr) minmax(0,1fr) 80px 130px minmax(110px,1fr)';

const Head: React.FC = () => (
  <Table.Header template={GRID}>
    <Table.HeaderCell />
    <Table.HeaderCell>Title</Table.HeaderCell>
    <Table.HeaderCell>Indexer</Table.HeaderCell>
    <Table.HeaderCell align="right">Size</Table.HeaderCell>
    <Table.HeaderCell>Status</Table.HeaderCell>
    <Table.HeaderCell align="right">Completed</Table.HeaderCell>
  </Table.Header>
);

const HistoryRow: React.FC<{ item: ActivityDownload }> = ({ item }) => {
  const cover = (item as ActivityDownload & { cover_url?: string }).cover_url;
  return (
    <Table.Row template={GRID} muted={item.status === 'removed'}>
      <Table.Cell>
        <Cover src={cover} alt={item.title} kind={item.type === 'audiobook' ? 'audio' : 'book'} />
      </Table.Cell>

      <Table.Cell>
        <div className="flex items-center gap-2 min-w-0">
          <TypePill type={item.type} />
          <ProtocolBadge protocol={item.protocol} />
          <span className="text-card-title font-medium text-text-primary truncate" title={item.title}>
            {cleanTitle(item.title)}
          </span>
        </div>
      </Table.Cell>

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

      <Table.Cell align="right">
        <span className="text-sm text-text-secondary tabular-nums whitespace-nowrap">
          {formatBytes(item.size_bytes)}
        </span>
      </Table.Cell>

      <Table.Cell>
        <DownloadStatusBadge status={item.status} />
      </Table.Cell>

      <Table.Cell align="right">
        <span
          className="text-sm text-text-tertiary tabular-nums whitespace-nowrap"
          title={item.completed_at ?? undefined}
        >
          {formatRelativeTime(item.completed_at ?? item.created_at)}
        </span>
      </Table.Cell>
    </Table.Row>
  );
};

export const DownloadHistoryTable: React.FC = () => {
  const { data, isLoading, isError } = useDownloadHistory();

  if (isLoading) {
    return (
      <Table.Root>
        <Head />
        {Array.from({ length: 6 }).map((_, i) => (
          <Table.Row key={i} template={GRID}>
            <Table.Cell>
              <Skeleton className="w-10 h-14 rounded-[3px]" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-52" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-20" />
            </Table.Cell>
            <Table.Cell align="right">
              <Skeleton className="h-4 w-12 ml-auto" />
            </Table.Cell>
            <Table.Cell>
              <Skeleton className="h-4 w-24" />
            </Table.Cell>
            <Table.Cell align="right">
              <Skeleton className="h-4 w-14 ml-auto" />
            </Table.Cell>
          </Table.Row>
        ))}
      </Table.Root>
    );
  }

  if (isError) {
    return (
      <div className="rounded-lg border border-accent-red/30 bg-accent-red/5 py-14 text-center">
        <AlertTriangle size={34} className="mx-auto mb-3 text-accent-red" />
        <p className="text-sm font-medium text-accent-red">Couldn't load download history</p>
        <p className="text-xs text-text-tertiary mt-1">The history service is unavailable right now.</p>
      </div>
    );
  }

  const items = data?.items ?? [];

  if (items.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-bg-secondary py-16 text-center">
        <HistoryIcon size={36} className="mx-auto mb-3 text-text-tertiary opacity-40" />
        <p className="text-sm text-text-secondary">No history yet</p>
        <p className="text-xs text-text-tertiary mt-1">
          Grabbed, imported, and failed downloads will be listed here.
        </p>
      </div>
    );
  }

  return (
    <Table.Root>
      <Head />
      {items.map((item) => (
        <HistoryRow key={item.id} item={item} />
      ))}
      {data && data.total > items.length && (
        <div className="px-4 py-2.5 text-center text-micro text-text-tertiary border-t border-border">
          Showing the {items.length} most recent of {data.total}
        </div>
      )}
    </Table.Root>
  );
};

export default DownloadHistoryTable;
