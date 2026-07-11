import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  BookOpen,
  Download,
  Settings,
  Library,
  ListChecks,
  LayoutGrid,
  Plus,
  Headphones,
  CalendarDays,
  PanelLeftClose,
  PanelLeft,
} from 'lucide-react';
import { clsx } from 'clsx';

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
}

interface NavSection {
  title: string;
  icon: React.ReactNode;
  items: NavItem[];
}

// Sonarr/Radarr-shaped: each media type gets the same trio —
//   Library (author grid) · Wanted (actionable queue) · All Titles (flat grid).
const SECTIONS: NavSection[] = [
  {
    title: 'Books',
    icon: <BookOpen size={13} />,
    items: [
      { to: '/books', label: 'Library', icon: <Library size={16} /> },
      { to: '/books/wanted', label: 'Wanted', icon: <ListChecks size={16} /> },
      { to: '/books/all', label: 'All Titles', icon: <LayoutGrid size={16} /> },
    ],
  },
  {
    title: 'Audio',
    icon: <Headphones size={13} />,
    items: [
      { to: '/audio', label: 'Library', icon: <Library size={16} /> },
      { to: '/audio/wanted', label: 'Wanted', icon: <ListChecks size={16} /> },
      { to: '/audio/all', label: 'All Titles', icon: <LayoutGrid size={16} /> },
    ],
  },
];

const TOP_LEVEL: NavItem[] = [
  { to: '/add', label: 'Add to Library', icon: <Plus size={16} /> },
  { to: '/calendar', label: 'Calendar', icon: <CalendarDays size={16} /> },
  { to: '/activity', label: 'Activity', icon: <Download size={16} /> },
  { to: '/settings', label: 'Settings', icon: <Settings size={16} /> },
];

export const Sidebar: React.FC = () => {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside
      className={clsx(
        'flex-shrink-0 h-full flex flex-col bg-sidebar border-r border-border transition-[width] duration-150',
        collapsed ? 'w-16' : 'w-[220px]'
      )}
    >
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-4 h-14 flex-shrink-0 border-b border-border">
        <div className="w-7 h-7 rounded-md bg-accent flex items-center justify-center flex-shrink-0">
          <BookOpen size={15} className="text-white" />
        </div>
        {!collapsed && (
          <span className="font-semibold text-sm tracking-tight text-text-primary whitespace-nowrap">
            PageTurnarr
          </span>
        )}
      </div>

      {/* Nav */}
      <nav className="flex-1 overflow-y-auto overflow-x-hidden py-3 flex flex-col gap-5 px-2.5">
        {SECTIONS.map((section) => (
          <div key={section.title} className="flex flex-col gap-0.5">
            {!collapsed ? (
              <p className="flex items-center gap-1.5 text-micro font-semibold uppercase tracking-wide text-text-tertiary px-2.5 mb-1.5">
                {section.title}
              </p>
            ) : (
              <div className="flex items-center justify-center text-text-tertiary h-6 mb-0.5">
                {section.icon}
              </div>
            )}
            {section.items.map((item) => (
              <SidebarLink key={item.to} {...item} collapsed={collapsed} />
            ))}
          </div>
        ))}

        {/* Top-level items */}
        <div className="flex flex-col gap-0.5 mt-auto pt-3 border-t border-border">
          {TOP_LEVEL.map((item) => (
            <SidebarLink key={item.to} {...item} collapsed={collapsed} />
          ))}
        </div>
      </nav>

      {/* Collapse toggle */}
      <div className="flex-shrink-0 border-t border-border p-2">
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="w-full h-8 flex items-center justify-center rounded-md text-text-tertiary hover:text-text-secondary hover:bg-bg-elevated transition-colors duration-150"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeft size={16} /> : <PanelLeftClose size={16} />}
        </button>
      </div>
    </aside>
  );
};

interface SidebarLinkProps extends NavItem {
  collapsed: boolean;
}

const SidebarLink: React.FC<SidebarLinkProps> = ({ to, label, icon, collapsed }) => {
  return (
    <NavLink
      to={to}
      end={to === '/books' || to === '/audio'}
      className={({ isActive }) =>
        clsx(
          'flex items-center gap-2.5 rounded-md text-sm font-medium transition-colors duration-150 whitespace-nowrap overflow-hidden',
          collapsed ? 'h-9 justify-center px-0' : 'h-8 px-2.5',
          isActive
            ? 'bg-accent text-white'
            : 'text-text-secondary hover:text-text-primary hover:bg-bg-elevated'
        )
      }
      title={collapsed ? label : undefined}
    >
      <span className="flex-shrink-0">{icon}</span>
      {!collapsed && <span className="truncate">{label}</span>}
    </NavLink>
  );
};

export default Sidebar;
