import React, { useState } from 'react';
import { errorMessage } from '../../utils/errorMessage';
import {
  Plus,
  Pencil,
  Trash2,
  Server,
  Layers,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Radio,
  BookOpen,
  Headphones,
} from 'lucide-react';
import { Button } from '../shared/Button';
import { Skeleton } from '../shared/Skeleton';
import { Toggle } from './SettingsLayout';
import { IndexerEditor } from './IndexerEditor';
import {
  useIndexers,
  useDeleteIndexer,
  useToggleIndexer,
  useTestIndexer,
  kindOf,
  type Indexer,
  type TestResult,
} from '../../hooks/useIndexers';

const IndexerRow: React.FC<{ indexer: Indexer; onEdit: () => void }> = ({ indexer, onEdit }) => {
  const del = useDeleteIndexer();
  const toggle = useToggleIndexer();
  const test = useTestIndexer();
  const [confirming, setConfirming] = useState(false);
  const [result, setResult] = useState<TestResult | null>(null);

  const isProwlarr = kindOf(indexer) === 'prowlarr';
  const Icon = isProwlarr ? Layers : Server;

  const runTest = () => {
    setResult(null);
    test.mutate(indexer.id, {
      onSuccess: (r) => setResult(r),
      onError: (e: unknown) =>
        setResult({
          success: false,
          indexer_id: indexer.id,
          error: errorMessage(e, 'Request failed'),
        }),
    });
  };

  const catCount = result?.capabilities?.categories?.length;

  return (
    <div className="flex flex-col gap-3 px-4 py-3.5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <Icon
            size={16}
            className={`mt-0.5 flex-shrink-0 ${indexer.enabled ? 'text-accent' : 'text-text-tertiary'}`}
          />

          <div className="flex flex-col gap-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <p className="text-card-title font-medium text-text-primary">{indexer.name}</p>
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-micro font-medium uppercase tracking-wide bg-bg-tertiary text-text-tertiary">
                {isProwlarr ? 'Prowlarr' : 'Newznab'}
              </span>
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-micro font-mono tabular-nums bg-bg-tertiary text-text-tertiary">
                P{indexer.priority}
              </span>
            </div>
            <p className="text-sm text-text-tertiary truncate font-mono max-w-md">{indexer.url}</p>
            <div className="flex items-center gap-3 mt-0.5">
              {indexer.supports_books && (
                <span className="inline-flex items-center gap-1 text-micro text-text-tertiary">
                  <BookOpen size={11} /> Books
                </span>
              )}
              {indexer.supports_audiobooks && (
                <span className="inline-flex items-center gap-1 text-micro text-text-tertiary">
                  <Headphones size={11} /> Audiobooks
                </span>
              )}
              {!indexer.api_key && (
                <span className="inline-flex items-center gap-1 text-micro text-accent-orange">
                  <AlertCircle size={11} /> No API key
                </span>
              )}
            </div>
            {indexer.last_error && (
              <p className="text-micro text-accent-red mt-0.5 truncate max-w-md" title={indexer.last_error}>
                Last error: {indexer.last_error}
              </p>
            )}
          </div>
        </div>

        {/* Right cluster: enable toggle + actions */}
        <div className="flex items-center gap-2 flex-shrink-0">
          <Toggle
            enabled={indexer.enabled}
            aria-label={`${indexer.enabled ? 'Disable' : 'Enable'} ${indexer.name}`}
            onChange={(enabled) => toggle.mutate({ id: indexer.id, enabled })}
          />
          {confirming ? (
            <div className="flex items-center gap-1.5">
              <Button
                variant="destructive"
                size="sm"
                loading={del.isPending}
                onClick={() => del.mutate(indexer.id, { onSuccess: () => setConfirming(false) })}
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
                aria-label={`Edit ${indexer.name}`}
                className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
              >
                <Pencil size={15} />
              </button>
              <button
                onClick={() => setConfirming(true)}
                aria-label={`Delete ${indexer.name}`}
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
              result.success ? 'text-accent-green' : 'text-accent-red'
            }`}
          >
            {result.success ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
            {result.success ? (
              <span>
                Connected
                {typeof catCount === 'number' && ` · ${catCount} categories`}
                {result.capabilities?.server?.title && ` · ${result.capabilities.server.title}`}
              </span>
            ) : (
              <span className="max-w-md truncate" title={result.error}>
                {result.error ?? 'Test failed'}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export const IndexersSection: React.FC = () => {
  const { data: indexers, isLoading, isError, error, refetch } = useIndexers();
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Indexer | null>(null);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (ix: Indexer) => {
    setEditing(ix);
    setEditorOpen(true);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div className="px-1">
          <h2 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
            Indexers
          </h2>
          <p className="text-sm text-text-tertiary mt-1 max-w-xl leading-relaxed">
            The sources the search pipeline fans out across. This list is the source of truth —
            add a Newznab indexer or point at Prowlarr, then Test to confirm connectivity.
          </p>
        </div>
        <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
          Add indexer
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
            Couldn't load indexers.
            <span className="block text-xs text-text-tertiary mt-1">
              {errorMessage(error, 'Backend unreachable')}
            </span>
          </p>
          <Button variant="secondary" size="sm" onClick={() => refetch()}>
            Retry
          </Button>
        </div>
      ) : !indexers || indexers.length === 0 ? (
        <div className="bg-bg-secondary rounded-md border border-border px-5 py-10 flex flex-col items-center gap-3 text-center">
          <Server size={26} className="text-text-tertiary opacity-40" />
          <p className="text-sm text-text-secondary">No indexers configured.</p>
          <p className="text-xs text-text-tertiary max-w-sm">
            Without at least one indexer, searches return nothing. Add a Newznab indexer or
            Prowlarr to start finding releases.
          </p>
          <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
            Add indexer
          </Button>
        </div>
      ) : (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {indexers.map((ix) => (
            <IndexerRow key={ix.id} indexer={ix} onEdit={() => openEdit(ix)} />
          ))}
        </div>
      )}

      {editorOpen && (
        <IndexerEditor
          isOpen={editorOpen}
          onClose={() => setEditorOpen(false)}
          indexer={editing}
        />
      )}
    </div>
  );
};

export default IndexersSection;
