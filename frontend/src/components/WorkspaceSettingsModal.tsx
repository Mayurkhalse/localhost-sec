import React, { useEffect, useState } from 'react';
import { X, Building2, Users, ShieldCheck, AlertCircle, CheckCircle2, Lock } from 'lucide-react';
import {
  addOrganizationMember,
  createOrganization,
  fetchOrganizationMembers,
} from '../services/api';

export interface WorkspaceUser {
  user_id: string;
  username: string;
  roles: string[];
  permissions: string[];
  tenant_id: string;
  org_id?: string | null;
}

export interface WorkspaceOrg {
  org_id: string;
  slug: string;
  name: string;
  status: string;
  membership_role?: string | null;
  membership_status?: string | null;
}

interface WorkspaceMember {
  membership_id: string;
  user_id: string;
  username: string;
  role_name: string;
  status: string;
}

interface WorkspaceSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  user: WorkspaceUser | null;
  activeOrg: WorkspaceOrg | null;
  onOrganizationsUpdated: () => Promise<void>;
}

export const WorkspaceSettingsModal: React.FC<WorkspaceSettingsModalProps> = ({
  isOpen,
  onClose,
  user,
  activeOrg,
  onOrganizationsUpdated,
}) => {
  const [members, setMembers] = useState<WorkspaceMember[]>([]);
  const [membersLoading, setMembersLoading] = useState(false);
  const [membersError, setMembersError] = useState<string | null>(null);

  const [newOrgSlug, setNewOrgSlug] = useState('');
  const [newOrgName, setNewOrgName] = useState('');
  const [memberUsername, setMemberUsername] = useState('');
  const [memberRole, setMemberRole] = useState('ANALYST');

  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const canViewMembers = Boolean(user?.permissions?.includes('members:view'));
  const canManageOrg = Boolean(user?.permissions?.includes('organization:manage'));
  const canManageMembers = Boolean(user?.permissions?.includes('members:manage'));

  useEffect(() => {
    if (!isOpen) return;
    setFeedback(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen || !user || !activeOrg || !canViewMembers) {
      setMembers([]);
      setMembersError(null);
      return;
    }
    setMembersLoading(true);
    setMembersError(null);
    fetchOrganizationMembers(activeOrg.slug)
      .then((rows) => setMembers(Array.isArray(rows) ? rows : []))
      .catch((err) => setMembersError(err instanceof Error ? err.message : 'Unable to load members'))
      .finally(() => setMembersLoading(false));
  }, [isOpen, user, activeOrg, canViewMembers]);

  if (!isOpen) return null;

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canManageOrg) return;
    setBusy(true);
    setFeedback(null);
    try {
      await createOrganization(newOrgSlug.trim().toLowerCase(), newOrgName.trim());
      setNewOrgSlug('');
      setNewOrgName('');
      await onOrganizationsUpdated();
      setFeedback({ type: 'success', text: 'Organization created and audited.' });
    } catch (err) {
      setFeedback({ type: 'error', text: err instanceof Error ? err.message : 'Failed to create organization' });
    } finally {
      setBusy(false);
    }
  };

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canManageMembers || !activeOrg) return;
    setBusy(true);
    setFeedback(null);
    try {
      await addOrganizationMember(activeOrg.slug, memberUsername.trim(), memberRole);
      setMemberUsername('');
      const updated = await fetchOrganizationMembers(activeOrg.slug);
      setMembers(Array.isArray(updated) ? updated : []);
      await onOrganizationsUpdated();
      setFeedback({ type: 'success', text: 'Membership updated and audited.' });
    } catch (err) {
      setFeedback({ type: 'error', text: err instanceof Error ? err.message : 'Failed to update membership' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="workspace-settings-title"
    >
      <div className="bg-white rounded-xl border border-slate-200 shadow-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 sticky top-0 bg-white z-10">
          <div className="flex items-center gap-2.5">
            <Building2 className="w-5 h-5 text-[#dc2626]" />
            <div>
              <h2 id="workspace-settings-title" className="text-base font-bold text-slate-900">
                Workspace Settings
              </h2>
              <p className="text-xs text-slate-500">
                Organization identity, active membership, and permission-aware governance
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close workspace settings"
            className="p-1.5 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-6 text-xs">
          {!user ? (
            <div className="p-4 rounded-lg border border-amber-200 bg-amber-50 text-amber-900 flex items-center gap-2">
              <Lock className="w-4 h-4 shrink-0" />
              <span>Sign in first to inspect organization settings, memberships, and RBAC permissions.</span>
            </div>
          ) : (
            <>
              {feedback && (
                <div
                  className={`p-3 rounded-lg border flex items-center gap-2 ${
                    feedback.type === 'success'
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                      : 'bg-red-50 border-red-200 text-red-800'
                  }`}
                >
                  {feedback.type === 'success' ? (
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                  ) : (
                    <AlertCircle className="w-4 h-4 shrink-0" />
                  )}
                  <span>{feedback.text}</span>
                </div>
              )}

              {/* Active Organization & Current Membership */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/70 space-y-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Active Organization
                  </div>
                  <div className="text-sm font-bold text-slate-900">
                    {activeOrg ? activeOrg.name : 'Default Tenant Scope'}
                  </div>
                  <div className="text-slate-600">
                    Slug: <span className="font-mono font-semibold">{activeOrg ? activeOrg.slug : user.tenant_id}</span>
                  </div>
                  <div className="text-slate-600">
                    Status:{' '}
                    <span className="font-semibold text-emerald-700">{activeOrg ? activeOrg.status : 'ACTIVE'}</span>
                  </div>
                </div>

                <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/70 space-y-1.5">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Current Membership & Role
                  </div>
                  <div className="text-sm font-bold text-slate-900">{user.username}</div>
                  <div className="text-slate-600">
                    Active Role:{' '}
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-red-50 text-[#dc2626] font-semibold">
                      <ShieldCheck className="w-3 h-3" />
                      {user.roles.join(', ') || 'NONE'}
                    </span>
                  </div>
                  <div className="text-slate-500">
                    Permissions: {user.permissions.length} granted
                  </div>
                </div>
              </div>

              {/* Organization Members */}
              <div className="border border-slate-200 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 font-bold text-slate-800">
                    <Users className="w-4 h-4 text-slate-500" />
                    <span>Organization Members</span>
                  </div>
                  {!canViewMembers && (
                    <span className="text-[11px] text-amber-700 font-medium">Requires members:view permission</span>
                  )}
                </div>

                {!activeOrg ? (
                  <p className="text-slate-500">Select an organization in the workspace switcher to view members.</p>
                ) : !canViewMembers ? (
                  <p className="text-slate-500">Your current role ({user.roles.join(', ')}) cannot list organization members.</p>
                ) : membersLoading ? (
                  <p className="text-slate-500">Loading members...</p>
                ) : membersError ? (
                  <p className="text-red-600">{membersError}</p>
                ) : members.length === 0 ? (
                  <p className="text-slate-500">No members assigned to this organization yet.</p>
                ) : (
                  <div className="divide-y divide-slate-100 border border-slate-100 rounded-md">
                    {members.map((m) => (
                      <div key={m.membership_id} className="flex items-center justify-between px-3 py-2">
                        <span className="font-medium text-slate-800">{m.username}</span>
                        <div className="flex items-center gap-2">
                          <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold">
                            {m.role_name}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                              m.status === 'ACTIVE'
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-amber-50 text-amber-700'
                            }`}
                          >
                            {m.status}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {canManageMembers && activeOrg && (
                  <form onSubmit={handleAddMember} className="pt-2 flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      placeholder="Username to add/update"
                      value={memberUsername}
                      onChange={(e) => setMemberUsername(e.target.value)}
                      required
                      className="flex-1 border border-slate-200 rounded-md px-3 py-1.5 text-xs"
                    />
                    <select
                      value={memberRole}
                      onChange={(e) => setMemberRole(e.target.value)}
                      className="border border-slate-200 rounded-md px-2.5 py-1.5 text-xs bg-white"
                    >
                      <option value="ADMIN">ADMIN</option>
                      <option value="SECURITY_OPERATOR">SECURITY_OPERATOR</option>
                      <option value="ANALYST">ANALYST</option>
                      <option value="VIEWER">VIEWER</option>
                    </select>
                    <button
                      type="submit"
                      disabled={busy}
                      className="px-3 py-1.5 rounded-md bg-slate-900 text-white font-semibold hover:bg-slate-800 disabled:opacity-50"
                    >
                      Save Member
                    </button>
                  </form>
                )}
              </div>

              {/* Create Organization (ADMIN only) */}
              <div className="border border-slate-200 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">Create Organization</span>
                  {!canManageOrg && (
                    <span className="text-[11px] text-amber-700 font-medium">ADMIN only (organization:manage)</span>
                  )}
                </div>
                {canManageOrg ? (
                  <form onSubmit={handleCreateOrg} className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      placeholder="org-slug (e.g. acme-soc)"
                      value={newOrgSlug}
                      onChange={(e) => setNewOrgSlug(e.target.value)}
                      required
                      minLength={3}
                      className="flex-1 border border-slate-200 rounded-md px-3 py-1.5 text-xs"
                    />
                    <input
                      type="text"
                      placeholder="Display Name"
                      value={newOrgName}
                      onChange={(e) => setNewOrgName(e.target.value)}
                      required
                      minLength={2}
                      className="flex-1 border border-slate-200 rounded-md px-3 py-1.5 text-xs"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="px-3 py-1.5 rounded-md bg-[#dc2626] text-white font-semibold hover:bg-red-700 disabled:opacity-50"
                    >
                      Create Org
                    </button>
                  </form>
                ) : (
                  <p className="text-slate-500">
                    Organization provisioning is restricted to ADMIN accounts.
                  </p>
                )}
              </div>

              {/* Unsupported Settings Notice */}
              <div className="border border-dashed border-slate-200 rounded-lg p-3 bg-slate-50/50 text-slate-500">
                <span className="font-semibold text-slate-700">Unavailable Controls:</span>{' '}
                Organization deletion, SAML/SSO provisioning, and custom billing are not implemented in the backend and are intentionally disabled.
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
