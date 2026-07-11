import React, { useState } from 'react';
import { errorDetail } from '../../utils/errorMessage';
import { clsx } from 'clsx';
import { AlertCircle, Server, Layers } from 'lucide-react';
import { Modal } from '../shared/Modal';
import { Button } from '../shared/Button';
import { Input } from '../shared/Input';
import { Toggle } from './SettingsLayout';
import {
  useCreateIndexer,
  useUpdateIndexer,
  kindOf,
  type Indexer,
  type IndexerFormValues,
  type IndexerKind,
} from '../../hooks/useIndexers';

interface EditorProps {
  isOpen: boolean;
  onClose: () => void;
  /** null/undefined => add mode. */
  indexer?: Indexer | null;
}

const DEFAULTS: IndexerFormValues = {
  name: '',
  kind: 'newznab',
  url: '',
  api_key: '',
  categories: '7020, 3030',
  enabled: true,
  priority: 25,
  supports_books: true,
  supports_audiobooks: true,
};

function valuesFrom(ix: Indexer): IndexerFormValues {
  return {
    name: ix.name,
    kind: kindOf(ix),
    url: ix.url,
    api_key: ix.api_key ?? '',
    categories: '', // not returned by the API; left blank, user can re-enter
    enabled: ix.enabled,
    priority: ix.priority,
    supports_books: ix.supports_books,
    supports_audiobooks: ix.supports_audiobooks,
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

export const IndexerEditor: React.FC<EditorProps> = ({ isOpen, onClose, indexer }) => {
  const editing = !!indexer;
  const createMut = useCreateIndexer();
  const updateMut = useUpdateIndexer();
  const saving = createMut.isPending || updateMut.isPending;
  const error = createMut.error || updateMut.error;

  const [v, setV] = useState<IndexerFormValues>(indexer ? valuesFrom(indexer) : DEFAULTS);
  const set = <K extends keyof IndexerFormValues>(key: K, value: IndexerFormValues[K]) =>
    setV((prev) => ({ ...prev, [key]: value }));

  const nameInvalid = v.name.trim().length === 0;
  const urlInvalid = v.url.trim().length === 0;
  const isProwlarr = v.kind === 'prowlarr';

  const handleSave = async () => {
    if (nameInvalid || urlInvalid) return;
    const payload: IndexerFormValues = { ...v, name: v.name.trim(), url: v.url.trim() };
    try {
      if (editing && indexer) {
        await updateMut.mutateAsync({ id: indexer.id, values: payload });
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
      title={editing ? `Edit indexer · ${indexer?.name}` : 'Add indexer'}
    >
      <div className="flex flex-col gap-5">
        {/* Kind picker — calm segmented control */}
        <div>
          <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary">Type</span>
          <div className="mt-1.5 inline-flex w-full items-center rounded-md border border-border-strong overflow-hidden">
            {(['newznab', 'prowlarr'] as IndexerKind[]).map((k, i) => (
              <button
                key={k}
                onClick={() => set('kind', k)}
                className={clsx(
                  'flex-1 inline-flex items-center justify-center gap-2 h-9 px-3 text-sm font-medium capitalize transition-colors duration-150',
                  i > 0 && 'border-l border-border-strong',
                  v.kind === k
                    ? 'bg-bg-elevated text-text-primary'
                    : 'text-text-secondary hover:text-text-primary hover:bg-bg-tertiary'
                )}
              >
                {k === 'prowlarr' ? <Layers size={15} /> : <Server size={15} />}
                {k}
              </button>
            ))}
          </div>
        </div>
        <p className="-mt-2 text-sm text-text-tertiary leading-relaxed">
          {isProwlarr
            ? 'Prowlarr aggregates many trackers behind one endpoint. Point this at your Prowlarr URL + API key; the search pipeline queries its combined /search.'
            : 'A direct Newznab indexer (NZBgeek, NZBPlanet, etc.). Categories below scope what gets searched.'}
        </p>

        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          <FieldRow label="Name" hint="A label you'll recognise in results">
            <Input
              className="w-56"
              placeholder={isProwlarr ? 'Prowlarr' : 'NZBgeek'}
              value={v.name}
              onChange={(e) => set('name', e.target.value)}
            />
          </FieldRow>

          <FieldRow
            label="URL"
            hint={isProwlarr ? 'e.g. http://localhost:9696' : 'Base URL, e.g. https://api.nzbgeek.info'}
          >
            <Input
              className="w-56"
              placeholder="https://…"
              value={v.url}
              onChange={(e) => set('url', e.target.value)}
            />
          </FieldRow>

          <FieldRow label="API key" hint="From the indexer's settings page">
            <Input
              className="w-56"
              type="password"
              placeholder="••••••••"
              value={v.api_key}
              onChange={(e) => set('api_key', e.target.value)}
            />
          </FieldRow>

          {!isProwlarr && (
            <FieldRow
              label="Categories"
              hint="Newznab category IDs to search (7020 ebooks · 3030 audiobooks)"
            >
              <Input
                className="w-56"
                placeholder="7020, 3030"
                value={v.categories}
                onChange={(e) => set('categories', e.target.value)}
              />
            </FieldRow>
          )}

          <FieldRow label="Priority" hint="Lower searches first (1 = highest)">
            <Input
              className="w-24"
              type="number"
              min={1}
              max={100}
              value={String(v.priority)}
              onChange={(e) => set('priority', Number(e.target.value) || 1)}
            />
          </FieldRow>

          <FieldRow label="Search for books" hint="Use this indexer for eBook releases">
            <Toggle enabled={v.supports_books} onChange={(b) => set('supports_books', b)} />
          </FieldRow>

          <FieldRow label="Search for audiobooks" hint="Use this indexer for audiobook releases">
            <Toggle
              enabled={v.supports_audiobooks}
              onChange={(b) => set('supports_audiobooks', b)}
            />
          </FieldRow>

          <FieldRow label="Enabled" hint="Off keeps the config but skips it during search">
            <Toggle enabled={v.enabled} onChange={(b) => set('enabled', b)} />
          </FieldRow>
        </div>

        {editing && (
          <p className="text-sm text-text-tertiary leading-relaxed">
            Leave the API key as the dots to keep it unchanged only if you re-enter it — saving
            writes whatever is in the field. Categories aren't read back from the server; re-enter
            them if you're changing the set.
          </p>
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
            disabled={nameInvalid || urlInvalid || saving}
          >
            {editing ? 'Save changes' : 'Add indexer'}
          </Button>
        </div>
      </div>
    </Modal>
  );
};

export default IndexerEditor;
