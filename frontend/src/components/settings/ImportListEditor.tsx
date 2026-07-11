import React, { useState } from 'react';
import { errorDetail } from '../../utils/errorMessage';
import { clsx } from 'clsx';
import { AlertCircle, List, Tag, Share2 } from 'lucide-react';
import { Modal } from '../shared/Modal';
import { Button } from '../shared/Button';
import { Input } from '../shared/Input';
import { Select } from '../shared/Select';
import { ProfileSelect } from '../shared/ProfileSelect';
import { Toggle } from './SettingsLayout';
import {
  useCreateImportList,
  useUpdateImportList,
  SOURCE_FIELDS,
  TYPE_LABELS,
  type ImportList,
  type ImportListFormValues,
  type ImportListType,
  type ImportMediaType,
} from '../../hooks/useImportLists';

interface EditorProps {
  isOpen: boolean;
  onClose: () => void;
  /** null/undefined => add mode. */
  list?: ImportList | null;
}

const TYPE_ICON: Record<ImportListType, React.ReactNode> = {
  openlibrary_list: <List size={15} />,
  openlibrary_subject: <Tag size={15} />,
  pageturnarr_instance: <Share2 size={15} />,
};

const DEFAULTS: ImportListFormValues = {
  name: '',
  type: 'openlibrary_list',
  enabled: true,
  source_config: {},
  monitor: 'all',
  quality_profile_id: null,
  auto_add: true,
  media_types: ['books'],
};

function valuesFrom(il: ImportList): ImportListFormValues {
  return {
    name: il.name,
    type: il.type,
    enabled: il.enabled,
    source_config: { ...il.source_config },
    monitor: il.monitor,
    quality_profile_id: il.quality_profile_id,
    auto_add: il.auto_add,
    media_types: il.media_types.length ? il.media_types : ['books'],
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

export const ImportListEditor: React.FC<EditorProps> = ({ isOpen, onClose, list }) => {
  const editing = !!list;
  const createMut = useCreateImportList();
  const updateMut = useUpdateImportList();
  const saving = createMut.isPending || updateMut.isPending;
  const error = createMut.error || updateMut.error;

  const [v, setV] = useState<ImportListFormValues>(list ? valuesFrom(list) : DEFAULTS);
  const set = <K extends keyof ImportListFormValues>(key: K, value: ImportListFormValues[K]) =>
    setV((prev) => ({ ...prev, [key]: value }));
  const setConfig = (key: string, value: string) =>
    setV((prev) => ({ ...prev, source_config: { ...prev.source_config, [key]: value } }));

  const fields = SOURCE_FIELDS[v.type];
  const nameInvalid = v.name.trim().length === 0;
  const missingRequired = fields.some(
    (f) => f.required && !(v.source_config[f.key] ?? '').trim()
  );
  const noMedia = v.media_types.length === 0;
  const invalid = nameInvalid || missingRequired || noMedia;

  const toggleMedia = (kind: ImportMediaType) => {
    set(
      'media_types',
      v.media_types.includes(kind)
        ? v.media_types.filter((m) => m !== kind)
        : [...v.media_types, kind]
    );
  };

  const handleSave = async () => {
    if (invalid) return;
    // Prune empty optional config keys so we don't persist blank strings.
    const cleanedConfig: Record<string, string> = {};
    for (const f of fields) {
      const val = (v.source_config[f.key] ?? '').trim();
      if (val) cleanedConfig[f.key] = val;
    }
    const payload: ImportListFormValues = {
      ...v,
      name: v.name.trim(),
      source_config: cleanedConfig,
    };
    try {
      if (editing && list) {
        await updateMut.mutateAsync({ id: list.id, values: payload });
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
      title={editing ? `Edit import list · ${list?.name}` : 'Add import list'}
    >
      <div className="flex flex-col gap-5">
        {/* Source type — segmented, calm. Locked on edit (changes the source shape). */}
        <div>
          <span className="text-micro font-medium uppercase tracking-wide text-text-tertiary">
            Source
          </span>
          <div className="mt-1.5 inline-flex w-full items-center rounded-md border border-border-strong overflow-hidden">
            {(Object.keys(SOURCE_FIELDS) as ImportListType[]).map((k, i) => (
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
          <FieldRow label="Name" hint="A label you'll recognise in the list">
            <Input
              className="w-56"
              placeholder="My sci-fi shelf"
              value={v.name}
              onChange={(e) => set('name', e.target.value)}
            />
          </FieldRow>

          {/* Dynamic source_config fields for the chosen type */}
          {fields.map((f) => (
            <FieldRow key={f.key} label={f.label} hint={f.hint}>
              <Input
                className="w-56"
                type={f.secret ? 'password' : 'text'}
                placeholder={f.placeholder}
                value={v.source_config[f.key] ?? ''}
                onChange={(e) => setConfig(f.key, e.target.value)}
              />
            </FieldRow>
          ))}

          <FieldRow label="Add as" hint="Which media kinds to create from each work">
            <div className="flex items-center gap-2">
              {(['books', 'audiobooks'] as ImportMediaType[]).map((m) => {
                const on = v.media_types.includes(m);
                return (
                  <button
                    key={m}
                    type="button"
                    onClick={() => toggleMedia(m)}
                    aria-pressed={on}
                    className={clsx(
                      'inline-flex items-center h-8 px-3 rounded-md text-sm font-medium capitalize transition-colors duration-150 border',
                      on
                        ? 'bg-accent/10 border-accent/40 text-accent'
                        : 'bg-transparent border-border-strong text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
                    )}
                  >
                    {m}
                  </button>
                );
              })}
            </div>
          </FieldRow>

          <FieldRow label="Monitor" hint="Monitor level newly added items get">
            <Select
              className="w-44"
              value={v.monitor}
              onChange={(e) => set('monitor', e.target.value as ImportListFormValues['monitor'])}
            >
              <option value="all">Monitored</option>
              <option value="none">Unmonitored</option>
            </Select>
          </FieldRow>

          <FieldRow label="Quality profile" hint="Stamped on items this list adds">
            <ProfileSelect
              className="w-44"
              mediaKind={v.media_types.includes('audiobooks') && !v.media_types.includes('books') ? 'audio' : 'book'}
              value={v.quality_profile_id}
              onChange={(id) => set('quality_profile_id', id)}
            />
          </FieldRow>

          <FieldRow label="Auto-add" hint="Off resolves + previews candidates but adds nothing">
            <Toggle enabled={v.auto_add} onChange={(b) => set('auto_add', b)} />
          </FieldRow>

          <FieldRow label="Enabled" hint="Off keeps the config but skips it on the sync tick">
            <Toggle enabled={v.enabled} onChange={(b) => set('enabled', b)} />
          </FieldRow>
        </div>

        {noMedia && (
          <p className="text-sm text-accent-orange">Pick at least one media kind to add.</p>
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
            {editing ? 'Save changes' : 'Add import list'}
          </Button>
        </div>
      </div>
    </Modal>
  );
};

export default ImportListEditor;
