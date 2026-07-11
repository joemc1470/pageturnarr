import React, { useState } from 'react';
import { errorMessage } from '../../utils/errorMessage';
import {
  Plus,
  Pencil,
  Trash2,
  BookOpen,
  Headphones,
  Star,
  AlertCircle,
  Layers,
} from 'lucide-react';
import { Button } from '../shared/Button';
import { Skeleton } from '../shared/Skeleton';
import { QualityProfileEditor } from './QualityProfileEditor';
import {
  useQualityProfiles,
  useDeleteQualityProfile,
  type QualityProfile,
} from '../../hooks/useQualityProfiles';

/** Best-first list of the allowed format tokens, for the summary line. */
function allowedLadder(p: QualityProfile): string[] {
  return [...p.items]
    .filter((i) => i.allowed)
    .sort((a, b) => b.position - a.position)
    .map((i) => i.quality.toUpperCase());
}

const ProfileRow: React.FC<{
  profile: QualityProfile;
  onEdit: () => void;
}> = ({ profile, onEdit }) => {
  const del = useDeleteQualityProfile();
  const [confirming, setConfirming] = useState(false);
  const ladder = allowedLadder(profile);
  const isAudio = profile.media_kind === 'audio';
  const MediaIcon = isAudio ? Headphones : BookOpen;

  return (
    <div className="relative flex items-start justify-between gap-4 px-4 py-3.5">
      <div className="flex items-start gap-3 min-w-0">
        <MediaIcon
          size={16}
          className={`mt-0.5 flex-shrink-0 ${isAudio ? 'text-accent-purple' : 'text-accent'}`}
        />

        <div className="flex flex-col gap-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <p className="text-card-title font-medium text-text-primary">{profile.name}</p>
            {profile.is_default && (
              <span className="inline-flex items-center gap-1 text-micro font-medium text-text-secondary">
                <Star size={10} className="text-accent-yellow" />
                Default
              </span>
            )}
          </div>

          {/* Ladder summary */}
          <div className="flex items-center gap-1 flex-wrap">
            {ladder.length === 0 ? (
              <span className="text-xs text-accent-red">No formats allowed</span>
            ) : (
              ladder.map((q, i) => (
                <React.Fragment key={q}>
                  <span
                    className={`text-micro font-mono px-1.5 py-0.5 rounded ${
                      q.toLowerCase() === profile.cutoff?.toLowerCase()
                        ? 'bg-accent-orange/15 text-accent-orange'
                        : 'bg-bg-tertiary text-text-secondary'
                    }`}
                  >
                    {q}
                  </span>
                  {i < ladder.length - 1 && (
                    <span className="text-text-tertiary text-[10px]">›</span>
                  )}
                </React.Fragment>
              ))
            )}
          </div>

          <p className="text-sm text-text-tertiary">
            {profile.upgrade_allowed
              ? profile.cutoff
                ? `Upgrades until ${profile.cutoff.toUpperCase()}`
                : 'Upgrades to the best allowed format'
              : 'Grab once · no upgrades'}
          </p>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center gap-1 flex-shrink-0">
        {confirming ? (
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-text-tertiary mr-1">Delete?</span>
            <Button
              variant="destructive"
              size="sm"
              loading={del.isPending}
              onClick={() => del.mutate(profile.id, { onSuccess: () => setConfirming(false) })}
            >
              Yes
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setConfirming(false)}>
              No
            </Button>
          </div>
        ) : (
          <>
            <button
              onClick={onEdit}
              aria-label={`Edit ${profile.name}`}
              className="p-1.5 rounded-md text-text-tertiary hover:text-text-primary hover:bg-bg-elevated transition-colors duration-150"
            >
              <Pencil size={15} />
            </button>
            <button
              onClick={() => setConfirming(true)}
              disabled={profile.is_default}
              title={
                profile.is_default
                  ? 'Default profiles can’t be deleted — point the default elsewhere first'
                  : `Delete ${profile.name}`
              }
              aria-label={`Delete ${profile.name}`}
              className="p-1.5 rounded-md text-text-tertiary hover:text-accent-red hover:bg-accent-red/10 transition-colors duration-150 disabled:opacity-30 disabled:cursor-not-allowed disabled:hover:bg-transparent disabled:hover:text-text-tertiary"
            >
              <Trash2 size={15} />
            </button>
          </>
        )}
      </div>

      {/* delete error */}
      {del.isError && !confirming && (
        <div className="absolute right-4 mt-12 text-xs text-accent-red">
          {errorMessage(del.error, 'Delete failed')}
        </div>
      )}
    </div>
  );
};

export const QualityProfilesSection: React.FC = () => {
  const { data: profiles, isLoading, isError, error, refetch } = useQualityProfiles();
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<QualityProfile | null>(null);

  const openCreate = () => {
    setEditing(null);
    setEditorOpen(true);
  };
  const openEdit = (p: QualityProfile) => {
    setEditing(p);
    setEditorOpen(true);
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div className="px-1">
          <h2 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">
            Quality Profiles
          </h2>
          <p className="text-sm text-text-tertiary mt-1 max-w-xl leading-relaxed">
            Ordered format ladders the search pipeline uses to rank releases, decide what's
            allowed, and when to stop upgrading. Books and audiobooks each fall back to their
            default profile.
          </p>
        </div>
        <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
          New profile
        </Button>
      </div>

      {isLoading ? (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="flex items-center gap-3 px-4 py-3.5">
              <Skeleton className="w-4 h-4 rounded" />
              <div className="flex flex-col gap-2 flex-1">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-3 w-64" />
              </div>
            </div>
          ))}
        </div>
      ) : isError ? (
        <div className="bg-bg-secondary rounded-md border border-accent-red/30 px-5 py-6 flex flex-col items-center gap-3 text-center">
          <AlertCircle size={22} className="text-accent-red" />
          <p className="text-sm text-text-secondary">
            Couldn't load quality profiles.
            <span className="block text-xs text-text-tertiary mt-1">
              {errorMessage(error, 'Backend unreachable')}
            </span>
          </p>
          <Button variant="secondary" size="sm" onClick={() => refetch()}>
            Retry
          </Button>
        </div>
      ) : !profiles || profiles.length === 0 ? (
        <div className="bg-bg-secondary rounded-md border border-border px-5 py-10 flex flex-col items-center gap-3 text-center">
          <Layers size={26} className="text-text-tertiary opacity-40" />
          <p className="text-sm text-text-secondary">No quality profiles yet.</p>
          <p className="text-xs text-text-tertiary max-w-sm">
            Defaults are normally seeded on startup. Create one to control which formats get
            grabbed and when upgrades stop.
          </p>
          <Button variant="primary" size="sm" icon={<Plus size={14} />} onClick={openCreate}>
            New profile
          </Button>
        </div>
      ) : (
        <div className="bg-bg-secondary rounded-md border border-border divide-y divide-border">
          {profiles.map((p) => (
            <ProfileRow key={p.id} profile={p} onEdit={() => openEdit(p)} />
          ))}
        </div>
      )}

      {editorOpen && (
        <QualityProfileEditor
          isOpen={editorOpen}
          onClose={() => setEditorOpen(false)}
          profile={editing}
        />
      )}
    </div>
  );
};

export default QualityProfilesSection;
