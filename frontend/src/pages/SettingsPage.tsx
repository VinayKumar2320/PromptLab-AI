import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Cpu, Download, KeyRound, RotateCcw, Server, Trash2 } from 'lucide-react';
import {
  apiFetch,
  getConfiguredBackendUrl,
  getRuntimeMode,
  setConfiguredBackendUrl,
  verifyBackendHealth,
} from '../services/api';
import { exportAllLocalData, kvClearAll } from '../standalone/storage';
import { Badge, Button, Card, PageHeader } from '../components/ui';

interface SettingsView {
  session_id: string;
  execution_mode: string;
  configured_keys: { provider: string; key_preview: string; expires_in_seconds: number }[];
  apple_silicon_profile: { recommended_models: string[]; ollama_keep_alive: string; ollama_max_concurrency: number; note: string };
  allow_local_ollama: boolean;
}

const KEY_PROVIDERS = ['openai', 'anthropic', 'gemini', 'groq', 'xai', 'openrouter', 'mistral', 'huggingface', 'custom'];

export function SettingsPage() {
  const qc = useQueryClient();
  const [provider, setProvider] = useState('openai');
  const [apiKey, setApiKey] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [backendInput, setBackendInput] = useState(() => getConfiguredBackendUrl());
  const [statusMsg, setStatusMsg] = useState('');

  const runtimeMode = getRuntimeMode();
  const { data } = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiFetch<SettingsView>('/api/v1/settings'),
  });

  const testAndSaveBackend = async () => {
    const cleaned = backendInput.trim().replace(/\/$/, '');
    if (!cleaned) {
      setConfiguredBackendUrl('');
      setStatusMsg('Switched to Standalone Browser Mode (zero backend calls).');
      qc.invalidateQueries();
      return;
    }
    const check = await verifyBackendHealth(cleaned);
    if (!check.healthy) {
      setStatusMsg(`Backend health check failed: ${check.message}`);
      return;
    }
    setConfiguredBackendUrl(cleaned);
    setStatusMsg(`${check.message} Active backend updated.`);
    qc.invalidateQueries();
  };

  const handleExportLocal = async () => {
    const dump = await exportAllLocalData();
    const blob = new Blob([JSON.stringify(dump, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'promptlab-local-data.json';
    a.click();
    URL.revokeObjectURL(url);
    setStatusMsg('Exported local browser data JSON.');
  };

  const handleResetLocal = async () => {
    if (!window.confirm('Reset all locally stored datasets, prompts, traces, and experiments?')) return;
    await kvClearAll();
    qc.invalidateQueries();
    setStatusMsg('Cleared local browser storage.');
  };

  const updateMode = async (execution_mode: string) => {
    await apiFetch('/api/v1/settings', { method: 'PUT', body: JSON.stringify({ execution_mode }) });
    qc.invalidateQueries({ queryKey: ['settings'] });
    setStatusMsg(`Execution mode updated to ${execution_mode}.`);
  };

  const saveKey = async () => {
    if (!apiKey.trim()) return;
    try {
      await apiFetch('/api/v1/settings/credentials', {
        method: 'POST',
        body: JSON.stringify({ provider, api_key: apiKey, base_url: baseUrl || null }),
      });
      setApiKey('');
      setBaseUrl('');
      setStatusMsg(`Stored ${provider} key in ephemeral backend session memory (never persisted to disk).`);
      qc.invalidateQueries({ queryKey: ['settings'] });
      qc.invalidateQueries({ queryKey: ['providers'] });
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : 'Failed to store key.');
    }
  };

  const removeKey = async (prov: string) => {
    await apiFetch(`/api/v1/settings/credentials/${prov}`, { method: 'DELETE' });
    qc.invalidateQueries({ queryKey: ['settings'] });
    qc.invalidateQueries({ queryKey: ['providers'] });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Settings & Runtime Configuration"
        description="Switch between Standalone Browser Mode, optional FastAPI backend, session-scoped BYOK keys, and local Ollama."
        badge={<Badge variant={runtimeMode === 'standalone' ? 'demo' : 'success'}>Runtime: {runtimeMode}</Badge>}
      />

      {statusMsg && (
        <div className="rounded-lg border border-indigo-200 dark:border-indigo-500/30 bg-indigo-50 dark:bg-indigo-500/10 p-3 text-xs text-indigo-800 dark:text-indigo-200">
          {statusMsg}
        </div>
      )}

      {/* Optional Backend URL */}
      <Card className="p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Server className="w-4 h-4 text-sky-500" />
          <h2 className="text-sm font-semibold">Optional FastAPI Backend Connection</h2>
        </div>
        <p className="text-xs text-slate-500 dark:text-zinc-400">
          Leave empty for GitHub Pages Standalone Mode (100% browser-executed). Or enter a running FastAPI backend URL
          to unlock live provider inference and local Ollama. Health checks strictly validate JSON responses (HTML fallbacks are rejected).
        </p>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            value={backendInput}
            onChange={(e) => setBackendInput(e.target.value)}
            placeholder="https://your-backend.example.com (empty = standalone)"
            className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono"
          />
          <Button onClick={testAndSaveBackend}>Verify & Apply</Button>
          {backendInput && (
            <Button variant="secondary" onClick={() => { setBackendInput(''); setConfiguredBackendUrl(''); qc.invalidateQueries(); setStatusMsg('Cleared backend URL; switched to standalone mode.'); }}>
              Use Standalone
            </Button>
          )}
        </div>
      </Card>

      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold">Execution Mode</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            { id: 'instant_demo', label: 'Instant Demo', desc: 'Zero API key, deterministic analysis & recorded benchmarks.' },
            { id: 'byok_live', label: 'Live BYOK Mode', desc: 'Requires optional backend + ephemeral session API keys.' },
            { id: 'local_ollama', label: 'Local Ollama', desc: 'Requires local FastAPI backend + Ollama daemon.' },
            { id: 'custom_endpoint', label: 'Custom Endpoint', desc: 'SSRF-validated OpenAI-compatible backend endpoint.' },
          ].map((m) => (
            <button
              key={m.id}
              onClick={() => updateMode(m.id)}
              className={`text-left p-3.5 rounded-xl border transition-colors space-y-1 ${
                data?.execution_mode === m.id
                  ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                  : 'border-slate-200 dark:border-zinc-800 hover:bg-slate-50 dark:hover:bg-zinc-900'
              }`}
            >
              <div className="text-sm font-semibold">{m.label}</div>
              <div className="text-xs text-slate-500 dark:text-zinc-400">{m.desc}</div>
            </button>
          ))}
        </div>
      </Card>

      <Card className="p-5 space-y-4">
        <div className="flex items-center gap-2">
          <KeyRound className="w-4 h-4 text-indigo-500" />
          <h2 className="text-sm font-semibold">Session-Scoped API Keys (Backend Memory Only)</h2>
        </div>
        <p className="text-xs text-slate-500 dark:text-zinc-400">
          For security, API keys are never persisted in localStorage, IndexedDB, or URLs. Connect the optional FastAPI backend to use BYOK keys.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <select value={provider} onChange={(e) => setProvider(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            {KEY_PROVIDERS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk-..." className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono" />
          <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="Optional base URL (HTTPS)" className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono" />
          <Button onClick={saveKey} disabled={runtimeMode === 'standalone'}>Save in Session</Button>
        </div>
        <div className="space-y-2">
          {(data?.configured_keys || []).map((k) => (
            <div key={k.provider} className="flex items-center justify-between text-xs p-2.5 rounded-lg border border-slate-200 dark:border-zinc-800">
              <div className="flex items-center gap-2">
                <Badge variant="success">{k.provider}</Badge>
                <span className="font-mono">{k.key_preview}</span>
              </div>
              <button onClick={() => removeKey(k.provider)} className="text-rose-500 hover:text-rose-400" aria-label={`Remove ${k.provider} key`}>
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-emerald-500" />
            <h2 className="text-sm font-semibold">Apple Silicon M1 Pro (16 GB RAM) Profile</h2>
          </div>
          <p className="text-xs text-slate-600 dark:text-zinc-400">{data?.apple_silicon_profile.note}</p>
          <div className="flex flex-wrap gap-2">
            {(data?.apple_silicon_profile.recommended_models || []).map((m) => (
              <Badge key={m} variant="demo">{m}</Badge>
            ))}
          </div>
          <pre className="text-xs font-mono bg-slate-950 text-zinc-200 p-3 rounded-lg overflow-x-auto">
{`brew install ollama && ollama serve
ollama pull llama3.2:3b   # ~2 GB download`}
          </pre>
        </Card>

        <Card className="p-5 space-y-3">
          <h2 className="text-sm font-semibold">Local Browser Data & Privacy</h2>
          <p className="text-xs text-slate-500 dark:text-zinc-400">
            In Standalone Mode, custom datasets, prompts, evaluations, and traces stay strictly inside your browser (IndexedDB).
          </p>
          <div className="flex flex-wrap gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={handleExportLocal}>
              <Download className="w-3.5 h-3.5" /> Export Local JSON
            </Button>
            <Button variant="danger" size="sm" onClick={handleResetLocal}>
              <RotateCcw className="w-3.5 h-3.5" /> Reset Local Data
            </Button>
          </div>
        </Card>
      </div>
    </div>
  );
}
