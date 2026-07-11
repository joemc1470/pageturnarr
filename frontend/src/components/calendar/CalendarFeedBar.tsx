import React, { useState } from 'react';
import { Calendar, Check, Copy, ExternalLink } from 'lucide-react';
import { Button } from '../shared/Button';
import { calendarFeedUrl } from '../../hooks/useCalendar';

/**
 * iCal subscribe bar — surfaces the tokenless feed URL so the calendar can be
 * subscribed in Google Calendar / Apple Calendar. Read-only field + a copy
 * button (the defining "subscribe" affordance), plus a direct open link.
 */
export const CalendarFeedBar: React.FC = () => {
  const url = calendarFeedUrl();
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(url);
      } else {
        // Fallback for non-secure contexts (e.g. LAN http).
        const ta = document.createElement('textarea');
        ta.value = url;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard blocked — the URL is still visible/selectable in the field.
    }
  };

  return (
    <div className="rounded-lg border border-border bg-bg-secondary p-3 flex items-center gap-3">
      <div className="flex items-center justify-center w-8 h-8 rounded-md bg-bg-tertiary text-accent flex-shrink-0">
        <Calendar size={16} />
      </div>

      <div className="flex flex-col gap-0.5 min-w-0 flex-1">
        <span className="text-card-title font-medium text-text-primary">
          Subscribe to this calendar
        </span>
        <span className="text-xs text-text-tertiary">
          Add upcoming releases to Google or Apple Calendar with this iCal feed.
        </span>
      </div>

      {/* Read-only URL field */}
      <input
        type="text"
        readOnly
        value={url}
        onFocus={(e) => e.currentTarget.select()}
        aria-label="iCal feed URL"
        className="hidden md:block w-72 flex-shrink-0 bg-bg-tertiary text-text-secondary rounded-md border border-border text-sm h-8 px-3 font-mono truncate focus:outline-none focus:border-accent focus:ring-1 focus:ring-accent"
      />

      <div className="flex items-center gap-1.5 flex-shrink-0">
        <Button
          variant={copied ? 'secondary' : 'primary'}
          size="md"
          icon={copied ? <Check size={14} /> : <Copy size={14} />}
          onClick={copy}
        >
          {copied ? 'Copied' : 'Copy'}
        </Button>
        <a href={url} target="_blank" rel="noopener noreferrer">
          <Button
            variant="secondary"
            size="md"
            icon={<ExternalLink size={14} />}
            aria-label="Open feed in a new tab"
          >
            Open
          </Button>
        </a>
      </div>
    </div>
  );
};

export default CalendarFeedBar;
