import React, { useState } from 'react';
import { errorMessage } from '../../utils/errorMessage';
import {
  Plus,
  Pencil,
  Trash2,
  List,
  Tag,
  Share2,
  RefreshCw,
  CheckCircle2,
  XCircle,
  AlertCircle,
  BookOpen,
  Headphones,
  Rss,
} from 'lucide-react';
import { Button } from '../shared/Button';
import { Skeleton } from '../shared/Skeleton';
import { Toggle } from './SettingsLayout';
import { ImportListEditor } from './ImportListEditor';
import {
  useImportLists,
  useDeleteImportList,
  useToggleImportList,
  useSyncImportList,
  TYPE_LABELS,
  type ImportList,
  type ImportListType,
  type ImportListSyncResult,
} from '../../hooks/useImportLists';

const TYPE_ICON: Record<ImportListType, React.ReactNode> = {
  openlibrary_list: <List size={16} />,
  openlibrary_subject: <Tag size={16} />,
  pageturnarr_instance: <Share2 size={16} />,
};

/** A compact, human description of the source so the row reads at a glance. */
function sourceSummary(il: ImportList): string {
  const c = il.source_config ?? {};
  switch (il.type) {
    case 'openlibrary_list':
      return c.username ? `${c.username} / ${c.list_id ?? '—'}` : c.list_id ?? 'No list id';
    case 'openlibrary_subject':
      return c.subject ?? 'No subject';
    case 'pageturnarr_instance':
      return c.url ?? 'No URL';
    default:
      return '';
  }
}

function syncOutcome(r: ImportListSyncResult): string {
  if (!r.auto_add) {
    return `Previewed ${r.resolved} · ${r.already_present} present · ${r.excluded} excluded (auto-add off)`;
  }
  const added = r.added_books + r.added_audiobooks;
  return `${added} added · ${r.already_present} present · ${r.excluded} excluded · ${r.resolved} resolved`;
}

const ImportListRow: React.FC<{ list: ImportList; onEdit: () => void }> = ({ list, onEdit }) => {
  const del = useDeleteImportList();
  const toggle = useToggleImportList();
  const sync = useSyncImportList();
  const [confirming, setConfirming] = useState(false);
  const [result, setResult] = useState<ImportListSyncResult | null>(null);

  const runSync = () => {
    setResult(null);
    sync.mutate(list.id, {
      onSuccess: (r) => setResult(r),
      onError: (e: unknown) =>
        setResult({
          import_list_id: list.id,
          name: list.name,
          resolved: 0,
          added_books: 0,
          added_audiobooks: 0,
          excluded: 0,
          already_present: 0,
          auto_add: list.auto_add,
          error: errorMessage(e, 'Sync failed'),
        }),
    });
  };

  return (
    <div className="flex flex-col gap-3 px-4 py-3.5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <span
            className={`mt-0.5 flex-shrink-0 ${list.enabled ? 'text-accent' : 'text-text-tertiary'}`}
          >
            {TYPE_ICON[list.type]}
          </span>

          <div className="flex flex-col gap-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <p className="text-card-title font-medium text-text-primary">{list.name}</p>
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-micro font-medium uppercase tracking-wide bg-bg-tertiary text-text-tertiary">
                {TYPE_LABELS[list.type]}
              </span>
              {!list.auto_add && (
                <span className="inline-flex items-center px-1.5 py-0.5 rounded text-micro font-medium uppercase tracking-wide bg-bg-tertiary text-text-tertiary">
                  Preview
                </span>
              )}
            </div>
            <p className="text-sm text-text-tertiary truncate font-mono max-w-md">
              {sourceSummary(list)}
            </p>
            <div className="flex items-center gap-3 mt-0.5">
              {list.media_types.includes('books') && (
                <span className="inline-flex items-center gap-1 text-micro text-text-tertiary">
                  <BookOpen size={11} /> Books
                </span>
              )}
              {list.media_types.includes('audiobooks') && (
                <span className="inline-flex items-center gap-1 text-micro text-text-tertiary">
                  <Headphones size={11} /> Audiobooks
                </span>
              )}
              <span className="inline-flex items-center gap-1 text-micro text-text-tertiary">
                {list.monitor === 'all' ? 'Monitored' : 'Unmonitored'}
              </span>
              {list.last_synced_at && (
                <span
                  className="inline-flex items-center gap-1 text-micro text-text-tertiary tabular-nums"
                  title={`Last synced ${new Date(list.last_synced_at).toLocaleString()}`}
                >
                  Synced {new Date(list.last_synced_at).toLocaleDateString()}
                </span>
              )}
            </div>
            {list.last_sync_status && (
              <p
                className="text-micro text-text-tertiary mt-0.5 truncate max-w-md"
                title={list.last_sync_status}
              >
                {list.last_sync_status}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 flex-shrink-0">
          <Toggle
            enabled={list.enabled}
            aria-label={`${list.enabled ? 'Disable' : 'Enable'} ${list.name}`}
            onChange={(enabled) => toggle.mutate({ id: list.id, enabled })}
          />
          {confirming ? (
            <div className="flex items-center gap-1.5">
              <Button
                variant="destructive"
                size="sm"
                loading={del.isPending}
                onClick={() => del.mutate(list.id, { onSuccess: () => setConfirming(false) })}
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
                aria-label={`Edit ${list.name}`}
                className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
              >
                <Pencil size={15} />
              </button>
              <button
                onClick={() => setConfirming(true)}
                aria-label={`Delete ${list.name}`}
                className="p-1.5 rounded-md text-text-tertiary hover:text-accent-red hover:bg-accent-red/10 transition-colors duration-150"
              >
                <Trash2 size={15} />
              </button>
            </>
          )}
        </div>
      </div>

      {/* Sync row */}
      <div className="flex items-center gap-3 pl-7">
        <Button
          variant="secondary"
          size="sm"
          icon={<RefreshCw size={13} />}
          onClick={runSync}
          loading={sync.isPending}
        >
          Sync
        </Button>

        {result && (
          <div
            className={`flex items-center gap-1.5 text-sm font-medium ${
              result.error ? 'text-accent-red' : 'text-accent-green'
            }`}
          >
            {result.error ? <XCircle size={14} /> : <CheckCircle2 size={14} />}
            {result.error ? (
              <span className="max-w-md truncate" title={result.error}>
                {result.error}
              </span>
            ) : (
              <span>{syncOutcome(result)}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export const ImportListsSection: React.FC = () => {
  const { data: lists, isLoading, isError, error, refetch } = useImportLists();
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<ImportList | null>(null);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (il: ImportList) => {
    setEditing(il);
    setEditorOpen(true);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div className="px-1">
          <h2 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
            Import Lists
          </h2>
          <p className="text-sm text-text-tertiary mt-1 max-w-xl leading-relaxed">
            Recurring sources that pull works into your library as monitored + wanted. Point at an
            OpenLibrary list or subject, or another PageTurnarr instance. Enabled lists sync on the
            daily tick — or hit Sync to run one now.
          </p>
        </div>
        <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
          Add list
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
            Couldn't load import lists.
            <span className="block text-xs text-text-tertiary mt-1">
              {errorMessage(error, 'Backend unreachable')}
            </span>
          </p>
          <Button variant="secondary" size="sm" onClick={() => refetch()}>
            Retry
          </Button>
        </div>
      ) : !lists || lists.length === 0 ? (
        <div className="bg-bg-secondary rounded-md border border-border px-5 py-10 flex flex-col items-center gap-3 text-center">
          <Rss size={26} className="text-text-tertiary opacity-40" />
          <p className="text-sm text-text-secondary">No import lists yet.</p>
          <p className="text-xs text-text-tertiary max-w-sm">
            Add a list to automatically pull books from an OpenLibrary list/subject or another
            PageTurnarr instance into your library.
          </p>
          <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
            Add list
          </Button>
        </div>
      ) : (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {lists.map((il) => (
            <ImportListRow key={il.id} list={il} onEdit={() => openEdit(il)} />
          ))}
        </div>
      )}

      {editorOpen && (
        <ImportListEditor
          isOpen={editorOpen}
          onClose={() => setEditorOpen(false)}
          list={editing}
        />
      )}
    </div>
  );
};

export default ImportListsSection;
