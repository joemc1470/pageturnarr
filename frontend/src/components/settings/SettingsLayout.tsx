import React from 'react';
import { clsx } from 'clsx';

interface SettingItem {
  label: string;
  description?: string;
  control: React.ReactNode;
}

interface SettingsSection {
  title: string;
  description?: string;
  items: SettingItem[];
}

interface SettingsLayoutProps {
  sections: SettingsSection[];
}

/**
 * A settings section — a labelled panel of label/description ↔ control rows.
 *
 * Functional theme (DESIGN.md): a micro uppercase section header sits above a
 * calm panel (bg-secondary + hairline border, rounded-md), rows split by thin
 * dividers with a comfortable height. No rounded-2xl cards, no glass. Matches
 * the Library/Activity panel grammar so Settings reads the same.
 */
export const SettingsGroup: React.FC<{ title: string; description?: string; items: SettingItem[] }> = ({
  title,
  description,
  items,
}) => {
  return (
    <section className="flex flex-col gap-2">
      <div className="px-1">
        <h2 className="text-micro font-semibold uppercase tracking-wide text-text-tertiary">{title}</h2>
        {description && (
          <p className="text-sm text-text-tertiary mt-1 max-w-xl leading-relaxed">{description}</p>
        )}
      </div>
      <div className="bg-bg-secondary rounded-md border border-border overflow-hidden divide-y divide-border">
        {items.map((item, i) => (
          <div key={i} className="flex items-center justify-between gap-4 px-4 py-3.5">
            <div className="flex flex-col gap-0.5 min-w-0">
              <p className="text-card-title font-medium text-text-primary">{item.label}</p>
              {item.description && (
                <p className="text-sm text-text-tertiary leading-relaxed">{item.description}</p>
              )}
            </div>
            <div className="flex-shrink-0">{item.control}</div>
          </div>
        ))}
      </div>
    </section>
  );
};

export const SettingsLayout: React.FC<SettingsLayoutProps> = ({ sections }) => {
  return (
    <div className="flex flex-col gap-8">
      {sections.map((section) => (
        <SettingsGroup
          key={section.title}
          title={section.title}
          description={section.description}
          items={section.items}
        />
      ))}
    </div>
  );
};

/**
 * Boolean switch — calm, neutral. Zinc track when off, blue accent when on,
 * 150ms color/transform transition (no spring). The one recognised pill-shaped
 * control we keep: a toggle reads instantly and is the clearest affordance for
 * an on/off setting (ease of use > pill-purity).
 */
export const Toggle: React.FC<{
  enabled: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  'aria-label'?: string;
}> = ({ enabled, onChange, disabled, 'aria-label': ariaLabel }) => {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={enabled}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={() => onChange(!enabled)}
      className={clsx(
        'relative w-9 h-5 rounded-full flex-shrink-0 transition-colors duration-150',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1 focus-visible:ring-offset-bg-secondary',
        'disabled:opacity-40 disabled:cursor-not-allowed',
        enabled ? 'bg-accent' : 'bg-bg-elevated'
      )}
    >
      <span
        className={clsx(
          'absolute top-0.5 left-0.5 w-4 h-4 bg-white rounded-full transition-transform duration-150',
          enabled ? 'translate-x-4' : 'translate-x-0'
        )}
      />
    </button>
  );
};

export default SettingsLayout;
