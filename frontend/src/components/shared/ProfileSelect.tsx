import React, { useMemo } from 'react';
import { Select } from './Select';
import { useQualityProfiles, type MediaKind } from '../../hooks/useQualityProfiles';

interface ProfileSelectProps {
  /** Which ladder the item uses — filters the options. */
  mediaKind: Extract<MediaKind, 'book' | 'audio'>;
  /** Currently selected profile id, or null/undefined for "use default". */
  value: number | null | undefined;
  onChange: (profileId: number | null) => void;
  label?: string;
  className?: string;
  disabled?: boolean;
}

/**
 * Quality-profile picker scoped to a media kind. Options are the profiles
 * whose media_kind matches (or `both`), with the kind's default surfaced as
 * the first "Default" choice (value = empty => null => backend falls back to
 * the default). Used in the Add flow and the item detail.
 */
export const ProfileSelect: React.FC<ProfileSelectProps> = ({
  mediaKind,
  value,
  onChange,
  label,
  className,
  disabled,
}) => {
  const { data: profiles, isLoading } = useQualityProfiles();

  const options = useMemo(
    () =>
      (profiles ?? []).filter((p) => p.media_kind === mediaKind || p.media_kind === 'both'),
    [profiles, mediaKind]
  );

  const defaultProfile = options.find((p) => p.is_default);
  const defaultLabel = defaultProfile
    ? `Default (${defaultProfile.name})`
    : 'Default';

  return (
    <Select
      label={label}
      className={className}
      value={value == null ? '' : String(value)}
      disabled={disabled || isLoading}
      onChange={(e) => {
        const v = e.target.value;
        onChange(v === '' ? null : Number(v));
      }}
    >
      <option value="">{isLoading ? 'Loading…' : defaultLabel}</option>
      {options
        .filter((p) => !p.is_default)
        .map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
    </Select>
  );
};

export default ProfileSelect;
