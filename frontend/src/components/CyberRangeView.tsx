import React, { useEffect, useState } from 'react';
import { Box, CheckCircle2, Play, Square, Trash2, Lock, AlertCircle } from 'lucide-react';
import {
  createCyberRange,
  deleteCyberRange,
  fetchCurrentUser,
  fetchCyberRange,
  loginUser,
  setAuthToken,
  stopCyberRange,
} from '../services/api';

interface RangeContainer {
  container_record_id: string;
  container_name: string;
  service_role: string;
  image: string;
  cpu_limit: string;
  memory_limit: string;
  pids_limit: number;
  health_status: string;
  state: string;
}

interface RangeData {
  range_id: string;
  name: string;
  scenario_name: string;
  state: string;
  network_name: string;
  isolation_mode: string;
  topology?: { nodes?: string[]; edges?: string[][] };
  error_message?: string | null;
  containers: RangeContainer[];
}

export const CyberRangeView: React.FC = () => {
  const [user, setUser] = useState<{ username: string; roles: string[]; permissions: string[] } | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [rangeName, setRangeName] = useState('sprint3-range');
  const [scenario, setScenario] = useState('black_sky');
  const [activeRange, setActiveRange] = useState<RangeData | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    fetchCurrentUser().then((u) => setUser(u));
  }, []);

  const canCreate = Boolean(user?.permissions?.includes('cyber_range:create'));
  const canControl = Boolean(user?.permissions?.includes('cyber_range:control'));

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await loginUser(username, password);
      setUser({ username: res.username, roles: res.roles, permissions: res.permissions });
      setPassword('');
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setBusy(false);
    }
  }

  function handleLogout() {
    setAuthToken(null);
    setUser(null);
    setActiveRange(null);
  }

  async function handleCreate() {
    setErrorMsg(null);
    setBusy(true);
    try {
      const created = await createCyberRange(rangeName, scenario);
      setActiveRange(created);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to create cyber-range');
    } finally {
      setBusy(false);
    }
  }

  async function handleRefresh() {
    if (!activeRange) return;
    setErrorMsg(null);
    try {
      const refreshed = await fetchCyberRange(activeRange.range_id);
      setActiveRange(refreshed);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to refresh range');
    }
  }

  async function handleStop() {
    if (!activeRange) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const stopped = await stopCyberRange(activeRange.range_id);
      setActiveRange(stopped);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to stop range');
    } finally {
      setBusy(false);
    }
  }

  async function handleCleanup() {
    if (!activeRange) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const cleaned = await deleteCyberRange(activeRange.range_id);
      setActiveRange(cleaned);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to clean up range');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900 tracking-tight">Docker Cyber-Range Infrastructure</h2>
          <p className="text-xs text-slate-500 mt-0.5">Per-run isolated containerized validation domain (Domain B)</p>
        </div>

        {user ? (
          <div className="flex items-center gap-3 text-xs">
            <span className="px-2.5 py-1 rounded bg-emerald-50 text-emerald-800 font-semibold border border-emerald-200">
              {user.username} ({user.roles.join(', ')})
            </span>
            <button
              onClick={handleLogout}
              className="px-2.5 py-1 rounded border border-slate-200 text-slate-600 hover:bg-slate-50"
            >
              Sign out
            </button>
          </div>
        ) : (
          <form onSubmit={handleLogin} className="flex items-center gap-2">
            <input
              type="text"
              placeholder="Username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="border border-slate-200 rounded px-2.5 py-1 text-xs"
            />
            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="border border-slate-200 rounded px-2.5 py-1 text-xs"
            />
            <button
              type="submit"
              disabled={busy}
              className="px-3 py-1 rounded bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
            >
              Sign in
            </button>
          </form>
        )}
      </div>

      {errorMsg && (
        <div className="p-3 rounded bg-red-50 border border-red-200 text-xs text-red-700 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Create Cyber-Range Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="text"
            aria-label="Cyber-Range Name"
            value={rangeName}
            onChange={(e) => setRangeName(e.target.value)}
            className="border border-slate-200 rounded px-3 py-1.5 text-xs font-mono"
            placeholder="Range name"
          />
          <select
            aria-label="Scenario"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            className="border border-slate-200 rounded px-3 py-1.5 text-xs"
          >
            <option value="black_sky">black_sky (T1499/T1110/T1059/T1046)</option>
            <option value="held_out_evaluation">held_out_evaluation (T1190/T1048)</option>
          </select>
        </div>

        {canCreate ? (
          <button
            onClick={handleCreate}
            disabled={busy}
            className="px-4 py-1.5 rounded bg-[#dc2626] text-white text-xs font-bold hover:bg-red-700 flex items-center gap-1.5"
          >
            <Play className="w-3.5 h-3.5" />
            Create Cyber-Range
          </button>
        ) : (
          <span className="text-xs text-slate-500 flex items-center gap-1.5">
            <Lock className="w-3.5 h-3.5" />
            Sign in as Operator or Admin to create cyber-ranges
          </span>
        )}
      </div>

      {activeRange && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-xs font-bold text-slate-900 font-mono">
                {activeRange.name} ({activeRange.range_id})
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                State: <span className="font-bold text-slate-800">{activeRange.state}</span> · Network:{' '}
                <span className="font-mono">{activeRange.network_name}</span> ({activeRange.isolation_mode})
              </div>
              {activeRange.error_message && (
                <div className="text-[11px] text-red-600 mt-1">{activeRange.error_message}</div>
              )}
            </div>

            {canControl && (
              <div className="flex items-center gap-2">
                <button
                  onClick={handleRefresh}
                  className="px-3 py-1.5 rounded border border-slate-200 text-xs font-semibold hover:bg-slate-50"
                >
                  Refresh
                </button>
                <button
                  onClick={handleStop}
                  disabled={busy}
                  className="px-3 py-1.5 rounded bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 flex items-center gap-1"
                >
                  <Square className="w-3 h-3" />
                  Stop Range
                </button>
                <button
                  onClick={handleCleanup}
                  disabled={busy}
                  className="px-3 py-1.5 rounded bg-slate-800 text-white text-xs font-semibold hover:bg-slate-900 flex items-center gap-1"
                >
                  <Trash2 className="w-3 h-3" />
                  Cleanup
                </button>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {activeRange.containers.map((c) => (
              <div key={c.container_record_id} className="bg-white border border-slate-200 rounded-lg p-4 shadow-2xs">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2">
                    <Box className="w-4 h-4 text-[#dc2626]" />
                    <span className="font-bold text-xs text-slate-900 font-mono">{c.service_role}</span>
                  </div>
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" />
                    {c.health_status}
                  </span>
                </div>
                <div className="text-[11px] font-mono text-slate-500">{c.container_name}</div>
                <div className="text-[10px] text-slate-400 mt-2">
                  CPU {c.cpu_limit} · Mem {c.memory_limit} · PIDs {c.pids_limit} · State: {c.state}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
