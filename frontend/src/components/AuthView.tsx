import React, { useState } from 'react';
import { ShieldAlert, KeyRound, UserPlus, LogOut, AlertCircle, CheckCircle2, Lock } from 'lucide-react';
import { loginUser, registerUser } from '../services/api';
import type { WorkspaceUser } from './WorkspaceSettingsModal';

interface AuthViewProps {
  user: WorkspaceUser | null;
  onLogout: () => void;
  onAuthSuccess?: () => void;
}

const ROLES = [
  { value: 'VIEWER', label: 'VIEWER (Read-only)' },
  { value: 'ANALYST', label: 'ANALYST (Investigations & AI)' },
  { value: 'SECURITY_OPERATOR', label: 'SECURITY_OPERATOR (Cyber-Range & Defense)' },
  { value: 'ADMIN', label: 'ADMIN (Full Governance)' },
];

export const AuthView: React.FC<AuthViewProps> = ({ user, onLogout, onAuthSuccess }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState('VIEWER');
  const [bootstrapSecret, setBootstrapSecret] = useState('');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  async function handleLoginSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await loginUser(username.trim(), password);
      setSuccessMsg(`Signed in as ${res.username}.`);
      setPassword('');
      onAuthSuccess?.();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleRegisterSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await registerUser(
        username.trim(),
        email.trim(),
        password,
        role,
        role !== 'VIEWER' ? bootstrapSecret : undefined
      );
      setSuccessMsg(`Account created and signed in as ${res.username} (${res.roles.join(', ')}).`);
      setPassword('');
      setBootstrapSecret('');
      onAuthSuccess?.();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setBusy(false);
    }
  }

  if (user) {
    return (
      <div className="max-w-xl mx-auto mt-6 bg-white border border-slate-200 rounded-lg shadow-2xs overflow-hidden" data-testid="auth-view-signed-in">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded bg-[#dc2626] flex items-center justify-center text-white">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Active Workspace Session</h2>
              <p className="text-xs text-slate-500">Authenticated JWT identity & RBAC context</p>
            </div>
          </div>
          <span className="px-2.5 py-1 rounded bg-emerald-50 text-emerald-800 text-xs font-semibold border border-emerald-200">
            ACTIVE
          </span>
        </div>

        <div className="p-6 space-y-4 text-xs">
          {successMsg && (
            <div className="p-3 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{successMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 rounded bg-slate-50 border border-slate-200">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Username</div>
              <div className="mt-1 font-semibold text-slate-900">{user.username}</div>
            </div>
            <div className="p-3 rounded bg-slate-50 border border-slate-200">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Active Tenant</div>
              <div className="mt-1 font-mono font-semibold text-slate-900">{user.tenant_id || 'default'}</div>
            </div>
            <div className="p-3 rounded bg-slate-50 border border-slate-200">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Roles</div>
              <div className="mt-1 font-semibold text-slate-900">{user.roles.join(', ')}</div>
            </div>
            <div className="p-3 rounded bg-slate-50 border border-slate-200">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Permissions</div>
              <div className="mt-1 font-semibold text-slate-900">{user.permissions.length} granted</div>
            </div>
          </div>

          <div className="pt-2 flex justify-end">
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded border border-slate-200 text-slate-700 hover:bg-red-50 hover:text-[#dc2626] hover:border-red-200 font-semibold transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-md mx-auto mt-6 bg-white border border-slate-200 rounded-lg shadow-2xs overflow-hidden" data-testid="auth-view">
      {/* Header */}
      <div className="px-6 py-5 border-b border-slate-100 flex items-center gap-3">
        <div className="w-9 h-9 rounded bg-[#dc2626] flex items-center justify-center text-white shadow-sm">
          <ShieldAlert className="w-5 h-5" />
        </div>
        <div>
          <h2 className="text-base font-bold text-slate-900 tracking-tight">BastionX Access</h2>
          <p className="text-xs text-slate-500">Sign in or register an operator workspace account</p>
        </div>
      </div>

      {/* Mode Switcher */}
      <div role="tablist" aria-label="Authentication mode" className="grid grid-cols-2 border-b border-slate-200 bg-slate-50 text-xs font-semibold">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'login'}
          onClick={() => {
            setMode('login');
            setErrorMsg(null);
            setSuccessMsg(null);
          }}
          className={`py-2.5 flex items-center justify-center gap-1.5 border-b-2 transition-colors ${
            mode === 'login'
              ? 'border-[#dc2626] bg-white text-[#dc2626]'
              : 'border-transparent text-slate-600 hover:text-slate-900'
          }`}
        >
          <KeyRound className="w-3.5 h-3.5" />
          Sign in
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'register'}
          onClick={() => {
            setMode('register');
            setErrorMsg(null);
            setSuccessMsg(null);
          }}
          className={`py-2.5 flex items-center justify-center gap-1.5 border-b-2 transition-colors ${
            mode === 'register'
              ? 'border-[#dc2626] bg-white text-[#dc2626]'
              : 'border-transparent text-slate-600 hover:text-slate-900'
          }`}
        >
          <UserPlus className="w-3.5 h-3.5" />
          Register
        </button>
      </div>

      <div className="p-6">
        {errorMsg && (
          <div role="alert" className="mb-4 p-3 rounded bg-red-50 border border-red-200 text-xs text-red-700 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {mode === 'login' ? (
          <form onSubmit={handleLoginSubmit} className="space-y-4">
            <div>
              <label htmlFor="auth-login-username" className="block text-xs font-semibold text-slate-700 mb-1">
                Username
              </label>
              <input
                id="auth-login-username"
                type="text"
                required
                minLength={3}
                placeholder="Enter username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-[#dc2626]"
              />
            </div>

            <div>
              <label htmlFor="auth-login-password" className="block text-xs font-semibold text-slate-700 mb-1">
                Password
              </label>
              <input
                id="auth-login-password"
                type="password"
                required
                minLength={8}
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-[#dc2626]"
              />
            </div>

            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-md bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white text-xs font-semibold transition-colors"
            >
              {busy ? 'Signing in...' : 'Sign in'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegisterSubmit} className="space-y-4">
            <div>
              <label htmlFor="auth-reg-username" className="block text-xs font-semibold text-slate-700 mb-1">
                Username
              </label>
              <input
                id="auth-reg-username"
                type="text"
                required
                minLength={3}
                maxLength={64}
                placeholder="e.g. sec_analyst"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-[#dc2626]"
              />
            </div>

            <div>
              <label htmlFor="auth-reg-email" className="block text-xs font-semibold text-slate-700 mb-1">
                Email
              </label>
              <input
                id="auth-reg-email"
                type="email"
                required
                placeholder="operator@bastionx.local"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-[#dc2626]"
              />
            </div>

            <div>
              <label htmlFor="auth-reg-password" className="block text-xs font-semibold text-slate-700 mb-1">
                Password
              </label>
              <input
                id="auth-reg-password"
                type="password"
                required
                minLength={8}
                placeholder="Minimum 8 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-[#dc2626]"
              />
            </div>

            <div>
              <label htmlFor="auth-reg-role" className="block text-xs font-semibold text-slate-700 mb-1">
                Role
              </label>
              <select
                id="auth-reg-role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="w-full border border-slate-200 rounded-md px-3 py-2 text-xs text-slate-900 bg-white focus:outline-none focus:border-[#dc2626]"
              >
                {ROLES.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>

            {role !== 'VIEWER' && (
              <div className="p-3 rounded bg-slate-50 border border-slate-200 space-y-2">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
                  <Lock className="w-3.5 h-3.5 text-[#dc2626]" />
                  <span>Bootstrap Secret Required</span>
                </div>
                <input
                  id="auth-reg-bootstrap"
                  type="password"
                  placeholder="BASTIONX_BOOTSTRAP_SECRET"
                  value={bootstrapSecret}
                  onChange={(e) => setBootstrapSecret(e.target.value)}
                  className="w-full border border-slate-200 rounded-md px-3 py-1.5 text-xs text-slate-900 bg-white focus:outline-none focus:border-[#dc2626]"
                />
                <p className="text-[11px] text-slate-500">
                  Privileged roles require the server&apos;s bootstrap secret. Leave as VIEWER for self-registration.
                </p>
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-md bg-[#dc2626] hover:bg-[#b91c1c] disabled:opacity-60 text-white text-xs font-semibold transition-colors"
            >
              {busy ? 'Creating account...' : 'Create account'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
};
