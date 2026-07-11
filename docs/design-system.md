# Design system

Pageturnarr is a background/utility app in the Sonarr/Radarr mold — a
set-and-glance tool you check in on, not a media app you live in. The UI
design follows from that: function-first and calm rather than decorative.

## Principles

1. **Ease of use is the #1 priority.** The things you actually do — add a
   book/author, see what's downloading, see what's missing — should be
   obvious and 1–2 clicks. No hover-only actions, no buried tabs. One clear
   primary action per screen, with labels/tooltips for discoverability.
   Every view has an explicit empty/loading/error state.
2. **Function-first, calm, scannable.** Real tables/lists you can read fast.
   Covers shrink to small thumbnails, never poster walls. Information-dense
   but organized.
3. **Nice but restrained.** Professional and clean, not decorated —
   Sonarr/Radarr clarity, with a more modern look.

## Palette (dark, neutral — zinc)

- Backgrounds: base `#09090b` (zinc-950), panel/card `#18181b` (zinc-900),
  elevated `#1f1f23`.
- Borders: `#27272a` (zinc-800), strong `#3f3f46` (zinc-700).
- Text: primary `#f4f4f5` (zinc-100), secondary `#a1a1aa` (zinc-400),
  tertiary `#71717a` (zinc-500).
- Accent (use sparingly — primary buttons, active nav, key links):
  `#3b82f6` (blue-500), hover `#2563eb`.
- Status (states only): imported/ok `#10b981` (emerald), queued/info
  `#3b82f6`, downloading/warn `#f59e0b` (amber), missing/failed `#ef4444`
  (red), wanted `#a1a1aa` (neutral).
- Per-media tint (subtle, icons/labels only): book = blue, audio = violet
  `#8b5cf6`.

## Typography

- System stack (`-apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif`).
- Scale: page-title 20px/600, section 15px/600, card-title 14px/500,
  body 14px/400, small 13px/400, label/micro 11px/500 uppercase
  tracking-wide. Tabular nums for counts/sizes/dates.

## Layout

- **Left sidebar** (persistent, ~220px): logo, nav items (icon + label,
  clear filled active state), optional collapse to icons.
- **Per-page header**: page title (left) + primary action + search (right),
  shared across pages.
- **Content**: tables/lists. Book/author lists use a small cover thumbnail
  (40×56), title, author, status badge, and inline key actions.

## Components

- **Buttons**: `rounded-md` (not full pills). Primary = filled accent,
  secondary = ghost/outline, destructive = red ghost.
- **Tables/rows**: header row with micro labels, comfortable row height,
  subtle hover (`bg-white/[0.02]`), thin `border-b`. No zebra striping.
- **Status badge**: small dot + label, semantic color, consistent
  everywhere.
- **Cards** (only where a grid makes sense, e.g. author/cover grid): small
  cover, title, meta, status — compact, not poster-sized.
- **View toggle**: grid (small covers) ↔ list, on Library / Wanted / author
  detail. Default grid.
- **Empty/loading/error states**: skeletons for loading, helpful empty copy
  with the primary action, honest error messaging.

## Motion

Quick, subtle transitions only (~150ms ease). No spring/pop animation, no
backdrop blur/translucency, no pill-everything.

## Anti-patterns

Heavy blur/glass, spring/bounce animation, full-pill buttons,
poster-forward grids, flat type hierarchy (page title same size as
labels), hover-hidden primary actions, pure-black backgrounds with
saturated accents.
