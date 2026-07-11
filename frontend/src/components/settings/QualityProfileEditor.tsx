import React, { useMemo, useState } from 'react';
import { errorDetail } from '../../utils/errorMessage';
import {
  ArrowUp,
  ArrowDown,
  Check,
  AlertCircle,
  BookOpen,
  Headphones,
  Flag,
} from 'lucide-react';
import { Modal } from '../shared/Modal';
import { Button } from '../shared/Button';
import { Input } from '../shared/Input';
import { Select } from '../shared/Select';
import { Toggle } from './SettingsLayout';
import {
  qualitiesFor,
  useCreateQualityProfile,
  useUpdateQualityProfile,
  type MediaKind,
  type QualityProfile,
  type QualityItem,
} from '../../hooks/useQualityProfiles';

interface EditorProps {
  isOpen: boolean;
  onClose: () => void;
  /** null/undefined => create mode. */
  profile?: QualityProfile | null;
}

/** UI row, ordered BEST-FIRST (top = most preferred). Position is derived
 *  on save as (n - 1 - index) so the storage rule "higher == better" holds. */
interface LadderRow {
  quality: string;
  allowed: boolean;
}

/** Build a best-first ladder for a brand-new profile of `kind`. */
function freshLadder(kind: MediaKind): LadderRow[] {
  return qualitiesFor(kind).map((q) => ({ quality: q, allowed: true }));
}

/** Convert persisted items (any order, higher position = better) → best-first rows. */
function rowsFromProfile(p: QualityProfile): LadderRow[] {
  const items = [...p.items].sort((a, b) => b.position - a.position);
  // Fold in any canonical qualities the stored ladder is missing so the
  // editor can always show the full vocabulary (disallowed by default).
  const present = new Set(items.map((i) => i.quality.toLowerCase()));
  const missing = qualitiesFor(p.media_kind)
    .filter((q) => !present.has(q))
    .map((q) => ({ quality: q, allowed: false }));
  return [
    ...items.map((i) => ({ quality: i.quality.toLowerCase(), allowed: i.allowed })),
    ...missing,
  ];
}

export const QualityProfileEditor: React.FC<EditorProps> = ({ isOpen, onClose, profile }) => {
  const editing = !!profile;
  const createMut = useCreateQualityProfile();
  const updateMut = useUpdateQualityProfile();
  const saving = createMut.isPending || updateMut.isPending;
  const error = createMut.error || updateMut.error;

  const [name, setName] = useState(profile?.name ?? '');
  const [mediaKind, setMediaKind] = useState<MediaKind>(profile?.media_kind ?? 'book');
  const [upgradeAllowed, setUpgradeAllowed] = useState(profile?.upgrade_allowed ?? true);
  const [cutoff, setCutoff] = useState<string | ''>(profile?.cutoff ?? '');
  const [rows, setRows] = useState<LadderRow[]>(() =>
    profile ? rowsFromProfile(profile) : freshLadder('book')
  );

  // When the media kind changes in CREATE mode, reset the ladder to that
  // kind's vocabulary (books vs audio are disjoint). In edit mode the kind
  // selector is locked (changing it would orphan the on-disk quality).
  const onChangeKind = (k: MediaKind) => {
    setMediaKind(k);
    setRows(freshLadder(k));
    setCutoff('');
  };

  const move = (index: number, dir: -1 | 1) => {
    setRows((prev) => {
      const next = [...prev];
      const target = index + dir;
      if (target < 0 || target >= next.length) return prev;
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  };

  const toggleAllowed = (index: number) => {
    setRows((prev) => {
      const next = [...prev];
      next[index] = { ...next[index], allowed: !next[index].allowed };
      return next;
    });
    // If the cutoff just got disallowed, clear it (a disallowed cutoff is
    // nonsensical — you can't be "satisfied" by a quality you reject).
    setCutoff((c) => (c && rows[index].quality === c && rows[index].allowed ? '' : c));
  };

  const allowedRows = useMemo(() => rows.filter((r) => r.allowed), [rows]);

  const nameInvalid = name.trim().length === 0;
  const noAllowed = allowedRows.length === 0;

  const buildItems = (): Array<Omit<QualityItem, 'id'>> => {
    const n = rows.length;
    return rows.map((r, i) => ({
      quality: r.quality,
      allowed: r.allowed,
      // top of list (i=0) is most preferred -> highest position.
      position: n - 1 - i,
      media_kind: mediaKind,
    }));
  };

  const handleSave = async () => {
    if (nameInvalid || noAllowed) return;
    const items = buildItems();
    // Don't persist a cutoff that isn't an allowed quality.
    const safeCutoff = cutoff && allowedRows.some((r) => r.quality === cutoff) ? cutoff : null;
    try {
      if (editing && profile) {
        await updateMut.mutateAsync({
          id: profile.id,
          patch: {
            name: name.trim(),
            cutoff: safeCutoff,
            upgrade_allowed: upgradeAllowed,
            items,
          },
        });
      } else {
        await createMut.mutateAsync({
          name: name.trim(),
          media_kind: mediaKind,
          cutoff: safeCutoff,
          upgrade_allowed: upgradeAllowed,
          items,
        });
      }
      onClose();
    } catch {
      // surfaced via `error` below
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      width="max-w-2xl"
      title={editing ? `Edit profile · ${profile?.name}` : 'New quality profile'}
    >
      <div className="flex flex-col gap-6">
        {/* Name + kind */}
        <div className="grid grid-cols-2 gap-4">
          <Input
            label="Profile name"
            placeholder="e.g. EPUB then anything"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
          />
          <Select
            label="Media type"
            value={mediaKind}
            disabled={editing}
            onChange={(e) => onChangeKind(e.target.value as MediaKind)}
          >
            <option value="book">eBook</option>
            <option value="audio">Audiobook</option>
          </Select>
        </div>
        {editing && (
          <p className="-mt-3 text-text-tertiary text-sm">
            Media type is locked after creation — it determines which formats the ladder uses.
          </p>
        )}

        {/* Quality ladder */}
        <div className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between">
            <h3 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
              Quality ladder
            </h3>
            <span className="text-text-tertiary text-xs">Best at top</span>
          </div>
          <p className="text-text-tertiary text-sm leading-relaxed">
            Releases are ranked by this order — the highest allowed format that exists wins.
            Untoggle a format to reject it entirely. Flag the cutoff to mark "good enough".
          </p>

          <div className="bg-bg-secondary rounded-md border border-border overflow-hidden divide-y divide-border mt-1">
            {rows.map((row, i) => {
              const isCutoff = cutoff === row.quality;
              return (
                <div
                  key={row.quality}
                  className={`flex items-center gap-3 px-4 py-3 ${
                    row.allowed ? '' : 'opacity-45'
                  }`}
                >
                  {/* Reorder */}
                  <div className="flex flex-col">
                    <button
                      onClick={() => move(i, -1)}
                      disabled={i === 0}
                      aria-label={`Move ${row.quality} up`}
                      className="text-text-tertiary hover:text-text-primary disabled:opacity-25 disabled:cursor-not-allowed transition-colors duration-150"
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      onClick={() => move(i, 1)}
                      disabled={i === rows.length - 1}
                      aria-label={`Move ${row.quality} down`}
                      className="text-text-tertiary hover:text-text-primary disabled:opacity-25 disabled:cursor-not-allowed transition-colors duration-150"
                    >
                      <ArrowDown size={14} />
                    </button>
                  </div>

                  {/* Rank */}
                  <span className="w-6 text-center text-xs font-mono tabular-nums text-text-tertiary">
                    {i + 1}
                  </span>

                  {/* Format name */}
                  <span className="flex-1 text-card-title font-medium uppercase tracking-wide text-text-primary">
                    {row.quality}
                  </span>

                  {/* Cutoff flag */}
                  <button
                    onClick={() => setCutoff(isCutoff ? '' : row.quality)}
                    disabled={!row.allowed}
                    title={
                      isCutoff
                        ? 'This is the cutoff — nothing better is sought once reached'
                        : 'Set as cutoff (good enough)'
                    }
                    className={`flex items-center gap-1 px-2 h-7 rounded-md text-xs font-medium transition-colors duration-150 disabled:opacity-30 disabled:cursor-not-allowed ${
                      isCutoff
                        ? 'bg-accent-orange/15 text-accent-orange'
                        : 'text-text-tertiary hover:text-text-secondary hover:bg-bg-elevated'
                    }`}
                  >
                    <Flag size={12} />
                    {isCutoff ? 'Cutoff' : ''}
                  </button>

                  {/* Allowed toggle */}
                  <button
                    onClick={() => toggleAllowed(i)}
                    aria-pressed={row.allowed}
                    aria-label={`${row.allowed ? 'Disallow' : 'Allow'} ${row.quality}`}
                    className={`w-6 h-6 rounded-md flex items-center justify-center transition-colors duration-150 ${
                      row.allowed
                        ? 'bg-accent-green text-white'
                        : 'bg-bg-elevated text-text-tertiary'
                    }`}
                  >
                    {row.allowed && <Check size={14} />}
                  </button>
                </div>
              );
            })}
          </div>

          {noAllowed && (
            <p className="text-accent-red text-xs mt-1">
              At least one format must stay allowed.
            </p>
          )}
        </div>

        {/* Cutoff + upgrades */}
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          <div className="flex items-center justify-between px-4 py-3.5 gap-4">
            <div className="flex flex-col gap-0.5 min-w-0">
              <p className="text-card-title font-medium text-text-primary">Upgrade until cutoff</p>
              <p className="text-sm text-text-tertiary leading-relaxed">
                Keep searching for a better release until the cutoff quality is on disk. Off = grab
                once, never upgrade.
              </p>
            </div>
            <Toggle
              enabled={upgradeAllowed}
              onChange={setUpgradeAllowed}
              aria-label="Upgrade until cutoff"
            />
          </div>
          <div className="flex items-center justify-between px-4 py-3.5 gap-4">
            <div className="flex flex-col gap-0.5 min-w-0">
              <p className="text-card-title font-medium text-text-primary">Cutoff</p>
              <p className="text-sm text-text-tertiary leading-relaxed">
                Once this quality (or better) is held, no upgrade is sought. "None" = always chase
                the top allowed format.
              </p>
            </div>
            <Select
              className="w-48 flex-shrink-0"
              value={cutoff}
              disabled={!upgradeAllowed}
              onChange={(e) => setCutoff(e.target.value)}
            >
              <option value="">None (chase the best)</option>
              {allowedRows.map((r) => (
                <option key={r.quality} value={r.quality}>
                  {r.quality.toUpperCase()}
                </option>
              ))}
            </Select>
          </div>
        </div>

        {/* Error */}
        {error && (
          <div className="flex items-center gap-2 rounded-md bg-accent-red/10 border border-accent-red/30 px-4 py-3 text-sm text-accent-red">
            <AlertCircle size={15} className="flex-shrink-0" />
            {errorDetail(error, 'Save failed')}
          </div>
        )}

        {/* Actions */}
        <div className="flex items-center justify-between pt-1">
          <span className="flex items-center gap-1.5 text-xs text-text-tertiary">
            {mediaKind === 'audio' ? <Headphones size={13} /> : <BookOpen size={13} />}
            {allowedRows.length} of {rows.length} formats allowed
          </span>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={handleSave}
              loading={saving}
              disabled={nameInvalid || noAllowed || saving}
            >
              {editing ? 'Save changes' : 'Create profile'}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
};

export default QualityProfileEditor;
