import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Cpu, KeyRound, Trash2 } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

interface SettingsView {
  session_id: string;
  execution_mode: string;
  max_concurrency: number;
  request_timeout_seconds: number;
  max_tokens: number;
  budget_limit_usd: number;
  budget_spent_usd: number;
  log_content: boolean;
  enable_semantic_cache: boolean;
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
  const [statusMsg, setStatusMsg] = useState('');

  const { data } = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiFetch<SettingsView>('/api/v1/settings'),
  });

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
      setStatusMsg(`Stored ${provider} key in ephemeral session memory (never persisted to disk).`);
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
        title="Settings & API Key Management"
        description="Configure execution modes, temporary session-scoped provider keys, SSRF-protected custom endpoints, and Apple Silicon Ollama limits."
      />

      {statusMsg && (
        <div className="rounded-lg border border-indigo-200 dark:border-indigo-500/30 bg-indigo-50 dark:bg-indigo-500/10 p-3 text-xs text-indigo-800 dark:text-indigo-200">
          {statusMsg}
        </div>
      )}

      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold">Execution Mode</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            { id: 'instant_demo', label: 'Instant Demo', desc: 'Zero API key, deterministic analysis & recorded benchmarks.' },
            { id: 'byok_live', label: 'Live BYOK Mode', desc: 'Use your ephemeral session-scoped API keys.' },
            { id: 'local_ollama', label: 'Local Ollama', desc: 'Private inference via local M1 Pro / desktop Ollama.' },
            { id: 'custom_endpoint', label: 'Custom Endpoint', desc: 'SSRF-validated OpenAI-compatible endpoint.' },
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
          <h2 className="text-sm font-semibold">Session-Scoped API Keys (In-Memory Only)</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <select value={provider} onChange={(e) => setProvider(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            {KEY_PROVIDERS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk-..." className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono" />
          <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="Optional base URL (HTTPS)" className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono" />
          <Button onClick={saveKey}>Save in Session</Button>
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
{`# Local Ollama setup (macOS Apple Silicon)
brew install ollama
ollama serve
ollama pull llama3.2:3b   # ~2.0 GB download, runs smoothly in 16 GB RAM`}
        </pre>
      </Card>
    </div>
  );
}
