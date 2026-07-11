import React from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { LayoutProvider, useLayout } from './LayoutContext';

/**
 * App shell: Sidebar + ONE shared TopBar + routed content via <Outlet>.
 *
 * This is a layout route — mount it once in the router and every page renders
 * through the Outlet, inheriting the same header. Pages configure that header
 * with `usePageHeader(...)` and read the global search with `useGlobalSearch()`.
 */
const LayoutInner: React.FC = () => {
  const { header, search, setSearch } = useLayout();

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[var(--bg-primary)]">
      <Sidebar />
      <main className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <TopBar
          title={header.title}
          subtitle={header.subtitle}
          actions={header.actions}
          onSearch={header.hideSearch ? undefined : setSearch}
          searchValue={search}
        />
        <div className="flex-1 flex flex-col min-w-0 overflow-y-auto overflow-x-hidden">
          <Outlet />
        </div>
      </main>
    </div>
  );
};

export const Layout: React.FC = () => (
  <LayoutProvider>
    <LayoutInner />
  </LayoutProvider>
);

export default Layout;
