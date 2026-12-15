import React, { useEffect, useRef, useState } from 'react';
import {
  LayoutGrid,
  Network,
  Sliders,
  Box,
  BarChart3,
  Sparkles,
  FileText,
  Settings,
  ShieldAlert,
  ChevronDown,
  Cpu,
  Terminal,
  Crosshair,
  Check,
  AlertCircle,
  Loader2,
  LogOut,
  KeyRound,
} from 'lucide-react';
import type { WorkspaceOrg, WorkspaceUser } from './WorkspaceSettingsModal';

interface SidebarProps {
  currentTab: string;
  onTabChange: (tab: string) => void;
  user: WorkspaceUser | null;
  organizations: WorkspaceOrg[];
  activeOrg: WorkspaceOrg | null;
  workspaceLoading: boolean;
  workspaceError: string | null;
  onSelectOrganization: (orgSlug: string) => Promise<void>;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentTab,
  onTabChange,
  user,
  organizations,
  activeOrg,
  workspaceLoading,
  workspaceError,
  onSelectOrganization,
  onOpenSettings,
  onLogout,
}) => {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [switchingSlug, setSwitchingSlug] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement | null>(null);

  const menuItems = [
    { id: 'overview', label: 'Overview', icon: LayoutGrid },
    { id: 'simulations', label: 'Simulations', icon: Network },
    { id: 'policy-stack', label: 'Policy stack', icon: Sliders },
    { id: 'cyber-range', label: 'Cyber-range', icon: Box },
    { id: 'benchmarks', label: 'Benchmarks', icon: BarChart3 },
    { id: 'ai-reasoning', label: 'AI reasoning', icon: Sparkles },
    { id: 'investigations', label: 'Investigations', icon: Crosshair },
    { id: 'terminal', label: 'Terminal / CLI', icon: Terminal },
    { id: 'auth', label: user ? 'Account' : 'Login / Register', icon: KeyRound },
  ];

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDropdownOpen(false);
    };
    document.addEventListener('mousedown', handleOutside);
    window.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      window.removeEventListener('keydown', handleKey);
    };
  }, []);

  const handleSelectOrg = async (slug: string) => {
    setSwitchingSlug(slug);
    setDropdownOpen(false);
    try {
      await onSelectOrganization(slug);
    } finally {
      setSwitchingSlug(null);
    }
  };

  const activeLabel = !user
    ? 'Sign in to select org'
    : activeOrg
      ? activeOrg.name
      : user.tenant_id !== 'default'
        ? user.tenant_id
        : 'Default workspace';

  return (
    <aside className="w-64 bg-white border-r border-slate-200 flex flex-col justify-between shrink-0 md:h-screen md:sticky md:top-0 overflow-y-auto">
      <div>
        {/* Brand Header */}
        <div className="p-5 border-b border-slate-100">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded bg-[#dc2626] flex items-center justify-center text-white shadow-sm">
              <ShieldAlert className="w-5 h-5 fill-white" />
            </div>
            <div>
              <div className="font-bold text-slate-900 tracking-wider text-sm flex items-center gap-1.5">
                BASTION X
              </div>
              <div className="text-[10px] text-slate-400 font-semibold tracking-widest uppercase">
                DEFENCE SIMULATOR
              </div>
            </div>
          </div>
        </div>

        {/* Workspace Selector */}
        <div className="px-5 pt-4 pb-2 relative" ref={dropdownRef}>
          <label
            htmlFor="workspace-selector-btn"
            className="text-[10px] font-bold tracking-wider text-slate-400 uppercase block mb-1.5"
          >
            WORKSPACE
          </label>
          <button
            id="workspace-selector-btn"
            data-testid="workspace-selector-button"
            type="button"
            aria-haspopup="listbox"
            aria-expanded={dropdownOpen}
            onClick={() => setDropdownOpen((v) => !v)}
            className="w-full flex items-center justify-between border border-slate-200 rounded-md px-3 py-2 text-xs font-semibold text-slate-800 bg-white hover:bg-slate-50 cursor-pointer shadow-2xs focus:outline-none focus:ring-2 focus:ring-red-500/30"
          >
            <span className="truncate">{activeLabel}</span>
            {workspaceLoading ? (
              <Loader2 className="w-3.5 h-3.5 text-slate-400 animate-spin shrink-0" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            )}
          </button>

          {user && (
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
              <span className="truncate font-medium">
                {user.username} · <span className="font-bold text-slate-700">{user.roles[0] || 'USER'}</span>
              </span>
              <button
                type="button"
                onClick={onLogout}
                title="Log out of workspace"
                aria-label="Log out of workspace"
                className="text-slate-400 hover:text-[#dc2626] p-0.5 rounded"
              >
                <LogOut className="w-3 h-3" />
              </button>
            </div>
          )}

          {workspaceError && (
            <div
              role="alert"
              data-testid="workspace-error-banner"
              className="mt-2 p-2 rounded border border-red-200 bg-red-50 text-[11px] text-red-700 flex items-start gap-1.5"
            >
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{workspaceError}</span>
            </div>
          )}

          {dropdownOpen && (
            <div
              role="listbox"
              aria-label="Available organizations"
              data-testid="workspace-dropdown"
              className="absolute left-5 right-5 mt-1 z-30 bg-white border border-slate-200 rounded-lg shadow-lg py-1 max-h-64 overflow-y-auto"
            >
              {!user ? (
                <button
                  type="button"
                  onClick={() => {
                    setDropdownOpen(false);
                    onTabChange('auth');
                  }}
                  className="w-full text-left px-3 py-2 text-[11px] text-[#dc2626] font-semibold hover:bg-red-50/70"
                >
                  Login or register to load workspaces →
                </button>
              ) : workspaceLoading ? (
                <div className="px-3 py-2 text-[11px] text-slate-500 flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Loading organizations...</span>
                </div>
              ) : organizations.length === 0 ? (
                <div className="px-3 py-2 text-[11px] text-slate-500">
                  No active organizations available for this account.
                </div>
              ) : (
                organizations.map((org) => {
                  const isActive = activeOrg?.slug === org.slug || user.tenant_id === org.slug;
                  const isBusy = switchingSlug === org.slug;
                  return (
                    <button
                      key={org.org_id}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      disabled={isBusy}
                      data-testid={`workspace-option-${org.slug}`}
                      onClick={() => handleSelectOrg(org.slug)}
                      className={`w-full text-left px-3 py-2 text-xs flex items-center justify-between hover:bg-slate-50 ${
                        isActive ? 'bg-red-50/70 text-[#dc2626] font-semibold' : 'text-slate-700'
                      }`}
                    >
                      <div className="min-w-0 pr-2">
                        <div className="truncate">{org.name}</div>
                        <div className="text-[10px] text-slate-400 font-mono truncate">
                          {org.slug} · {org.membership_role || 'MEMBER'}
                        </div>
                      </div>
                      {isBusy ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                      ) : isActive ? (
                        <Check className="w-3.5 h-3.5 text-[#dc2626] shrink-0" />
                      ) : null}
                    </button>
                  );
                })
              )}
            </div>
          )}
        </div>

        {/* Navigation Items */}
        <div className="px-3 pt-3">
          <label className="text-[10px] font-bold tracking-wider text-slate-400 uppercase block px-2 mb-2">
            OPERATIONS
          </label>
          <nav className="space-y-1">
            {menuItems.map((item) => {
              const Icon = item.icon;
              const isActive = currentTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`w-full flex items-center gap-3 px-3 py-2 text-xs font-medium rounded-md transition-all text-left ${
                    isActive
                      ? 'bg-[#dc2626] text-white shadow-sm'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100/70'
                  }`}
                >
                  <Icon className={`w-4 h-4 ${isActive ? 'text-white' : 'text-slate-500'}`} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Isolated by design Card */}
        <div className="p-4 mx-3 mt-6 border border-red-100 bg-red-50/40 rounded-lg">
          <div className="flex items-center gap-1.5 text-xs font-bold text-red-900 mb-1">
            <Cpu className="w-3.5 h-3.5 text-[#dc2626]" />
            <span>Isolated by design</span>
          </div>
          <p className="text-[11px] leading-relaxed text-slate-600">
            Train, evaluate and benchmark policies across private networks.
          </p>
        </div>
      </div>

      {/* Footer Area */}
      <div className="p-4 border-t border-slate-200 space-y-2">
        <a
          href="/docs"
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-2.5 text-xs text-slate-500 hover:text-slate-800 py-1"
        >
          <FileText className="w-3.5 h-3.5" />
          <span>Documentation</span>
        </a>
        <button
          type="button"
          data-testid="workspace-settings-button"
          onClick={onOpenSettings}
          className="w-full flex items-center gap-2.5 text-xs text-slate-500 hover:text-slate-800 py-1 cursor-pointer text-left"
        >
          <Settings className="w-3.5 h-3.5" />
          <span>Workspace settings</span>
        </button>
        <div className="pt-2 flex items-center gap-2.5">
          <div className="w-5 h-5 rounded bg-[#dc2626] text-[10px] font-bold text-white flex items-center justify-center">
            EX
          </div>
          <div className="text-[11px] leading-tight">
            <div className="font-semibold text-slate-800">
              {activeOrg ? activeOrg.name : 'Local workspace'}
            </div>
            <div className="text-[9px] text-slate-400 font-bold uppercase tracking-wider">
              {activeOrg ? activeOrg.slug : 'SIMULATED ONLY'}
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
};
