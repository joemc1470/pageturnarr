import React, {
  createContext,
  useContext,
  useState,
  useMemo,
  useEffect,
} from 'react';

// Context providers and their hooks intentionally share a module for one public API.
/* eslint-disable react-refresh/only-export-components */

/**
 * Per-route configuration for the ONE shared header that lives in Layout.
 *
 * Before this, every page rendered its own <TopBar> (and AuthorDetail
 * dropped it entirely), so the header jumped around and the global search
 * lived nowhere. Now Layout owns a single TopBar and pages push their
 * title/subtitle/actions into it via `usePageHeader`, while the global
 * search string lives here (URL-synced) so any page can read it.
 */
export interface HeaderConfig {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  /** Hide the global search input for this route (e.g. the Add page). */
  hideSearch?: boolean;
}

interface LayoutContextValue {
  header: HeaderConfig;
  setHeader: (cfg: HeaderConfig) => void;
  /** Global header search term, mirrored to the `?q=` URL param. */
  search: string;
  setSearch: (value: string) => void;
}

const LayoutContext = createContext<LayoutContextValue | null>(null);

const DEFAULT_HEADER: HeaderConfig = { title: 'Pageturnarr' };

export const LayoutProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const [header, setHeader] = useState<HeaderConfig>(DEFAULT_HEADER);

  // Seed the global search from ?q= on first mount so a shared/bookmarked
  // URL restores the query. We intentionally read the param once rather than
  // subscribing to the router, to keep this provider router-agnostic.
  const [search, setSearchState] = useState<string>(() => {
    if (typeof window === 'undefined') return '';
    return new URLSearchParams(window.location.search).get('q') ?? '';
  });

  const setSearch = (value: string) => setSearchState(value);

  // Keep ?q= in sync with the live search term without forcing a full
  // navigation (avoids clobbering route changes / adding history entries).
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const url = new URL(window.location.href);
    if (search) url.searchParams.set('q', search);
    else url.searchParams.delete('q');
    window.history.replaceState(window.history.state, '', url);
  }, [search]);

  const value = useMemo(
    () => ({ header, setHeader, search, setSearch }),
    [header, search]
  );

  return <LayoutContext.Provider value={value}>{children}</LayoutContext.Provider>;
};

export function useLayout(): LayoutContextValue {
  const ctx = useContext(LayoutContext);
  if (!ctx) throw new Error('useLayout must be used within <LayoutProvider>');
  return ctx;
}

/**
 * Read-only access to the global header search term. Library / grid pages
 * call this to filter their content against the shared search box.
 */
export function useGlobalSearch(): string {
  return useLayout().search;
}

/**
 * Push this route's header configuration into the shared TopBar.
 *
 * Pass a stable-enough config; it is re-applied whenever the memo deps you
 * close over change. Most pages just call it once with their title/subtitle
 * and an `actions` node.
 */
export function usePageHeader(config: HeaderConfig, deps: React.DependencyList): void {
  const { setHeader } = useLayout();
  useEffect(() => {
    setHeader(config);
    // Reset to a neutral header on unmount so a slow-mounting next route
    // doesn't briefly show the previous page's title.
    return () => setHeader(DEFAULT_HEADER);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
