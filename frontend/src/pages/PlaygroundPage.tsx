import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Play, Radio, SlidersHorizontal } from 'lucide-react';
import { apiFetch, getApiBase, getSessionId } from '../services/api';
import { ModelInfo, PlaygroundResult } from '../types/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

export function PlaygroundPage() {
  const [prompt, setPrompt] = useState('Return a JSON summary of why bounded concurrency prevents retry storms.');
  const [systemPrompt, setSystemPrompt] = useState('You are a concise distributed systems engineer.');
  const [temperature, setTemperature] = useState(0.2);
  const [topP, setTopP] = useState(0.95);
  const [maxTokens, setMaxTokens] = useState(512);
  const [selected, setSelected] = useState<string[]>([
    'demo::recorded-frontier-demo',
    'demo::recorded-balanced-demo',
  ]);
  const [results, setResults] = useState<PlaygroundResult[]>([]);
  const [streamText, setStreamText] = useState('');
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState('');

  const modelsQuery = useQuery({
    queryKey: ['models'],
    queryFn: () => apiFetch<{ models: ModelInfo[] }>('/api/v1/models'),
  });

  const toggleTarget = (key: string) => {
    setSelected((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < 4 ? [...prev, key] : prev
    );
  };

  const runCompare = async () => {
    setLoading(true);
    setError('');
    setStreamText('');
    try {
      const targets = selected.map((k) => {
        const [provider, model] = k.split('::');
        return { provider, model };
      });
      const res = await apiFetch<{ results: PlaygroundResult[] }>('/api/v1/playground/compare', {
        method: 'POST',
        body: JSON.stringify({
          targets,
          prompt,
          system_prompt: systemPrompt,
          temperature,
          top_p: topP,
          max_tokens: maxTokens,
        }),
      });
      setResults(res.results);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Execution failed.');
    } finally {
      setLoading(false);
    }
  };

  const runStream = async () => {
    if (!selected.length) return;
    const base = getApiBase();
    if (!base) {
      setError('SSE streaming requires the optional FastAPI backend. Use "Compare" above for standalone browser preview.');
      return;
    }
    setStreaming(true);
    setStreamText('');
    setError('');
    const [provider, model] = selected[0].split('::');
    try {
      const res = await fetch(`${base}/api/v1/playground/execute/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Session-Id': getSessionId() },
        body: JSON.stringify({ provider, model, prompt, system_prompt: systemPrompt, temperature, top_p: topP, max_tokens: maxTokens }),
      });
      const reader = res.body?.getReader();
      if (!reader) return;
      const decoder = new TextDecoder();
      let buf = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split('\n\n');
        buf = lines.pop() || '';
        for (const line of lines) {
          if (line.startsWith('data: ') && !line.includes('[DONE]')) {
            try {
              const payload = JSON.parse(line.slice(6));
              if (payload.chunk) setStreamText((prev) => prev + payload.chunk);
            } catch {
              // ignore partial chunk
            }
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Stream failed.');
    } finally {
      setStreaming(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Multi-Model Playground"
        description="Execute prompts in parallel across provider adapters with bounded concurrency, SSE streaming, and transparent metric provenance."
        badge={<Badge variant="demo">Up to 4 models side-by-side</Badge>}
      />

      <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
        <Card className="p-4 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <SlidersHorizontal className="w-4 h-4 text-indigo-500" />
            Parameters
          </div>
          <label className="block space-y-1 text-xs">
            <span className="flex justify-between"><span>Temperature</span><span className="font-mono">{temperature}</span></span>
            <input type="range" min={0} max={2} step={0.1} value={temperature} onChange={(e) => setTemperature(Number(e.target.value))} className="w-full" />
          </label>
          <label className="block space-y-1 text-xs">
            <span className="flex justify-between"><span>Top-p</span><span className="font-mono">{topP}</span></span>
            <input type="range" min={0.1} max={1} step={0.05} value={topP} onChange={(e) => setTopP(Number(e.target.value))} className="w-full" />
          </label>
          <label className="block space-y-1 text-xs">
            <span>Max Output Tokens</span>
            <input type="number" min={16} max={4096} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" />
          </label>
          <div className="space-y-1.5 pt-2 border-t border-slate-200 dark:border-zinc-800">
            <div className="text-xs font-semibold">Select Targets ({selected.length}/4)</div>
            <div className="max-h-64 overflow-y-auto space-y-1 pr-1">
              {(modelsQuery.data?.models || []).map((m) => {
                const key = `${m.provider}::${m.id}`;
                const active = selected.includes(key);
                return (
                  <button
                    key={key}
                    onClick={() => toggleTarget(key)}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg border text-xs transition-colors ${
                      active
                        ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-200'
                        : 'border-slate-200 dark:border-zinc-800 hover:bg-slate-50 dark:hover:bg-zinc-800'
                    }`}
                  >
                    <div className="font-medium truncate">{m.display_name}</div>
                    <div className="text-[10px] text-slate-500 font-mono">{m.provider} · {m.discovery_source}</div>
                  </button>
                );
              })}
            </div>
          </div>
        </Card>

        <div className="xl:col-span-3 space-y-4">
          <Card className="p-4 space-y-3">
            <input
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              placeholder="System instructions..."
              className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 px-3 py-2 text-xs font-mono"
            />
            <textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={4}
              placeholder="Enter prompt..."
              className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-3 text-sm font-mono"
            />
            <div className="flex flex-wrap gap-2">
              <Button onClick={runCompare} disabled={loading || selected.length === 0}>
                <Play className="w-4 h-4" />
                {loading ? 'Running Parallel Compare…' : `Compare (${selected.length})`}
              </Button>
              <Button variant="secondary" onClick={runStream} disabled={streaming || selected.length === 0}>
                <Radio className="w-4 h-4" />
                {streaming ? 'Streaming…' : 'Stream First Target (SSE)'}
              </Button>
            </div>
            {error && <p className="text-xs text-rose-500">{error}</p>}
          </Card>

          {streamText && (
            <Card className="p-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">SSE Stream Output</span>
                <Badge variant="info">{selected[0]}</Badge>
              </div>
              <pre className="text-xs font-mono bg-slate-950 text-emerald-300 p-3 rounded-lg whitespace-pre-wrap">{streamText}</pre>
            </Card>
          )}

          {results.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {results.map((r, i) => (
                <Card key={`${r.provider}-${r.model}-${i}`} className="p-4 space-y-3 flex flex-col">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-mono text-xs font-semibold truncate">{r.provider}/{r.model}</div>
                    <Badge variant={r.status === 'completed' ? 'success' : 'danger'}>{r.status}</Badge>
                  </div>
                  {r.error_message ? (
                    <div className="text-xs text-rose-600 dark:text-rose-400 bg-rose-50 dark:bg-rose-500/10 p-3 rounded-lg">
                      {r.error_message}
                    </div>
                  ) : (
                    <pre className="text-xs font-mono bg-slate-950 text-zinc-100 p-3 rounded-lg overflow-x-auto whitespace-pre-wrap flex-1">
                      {r.output}
                    </pre>
                  )}
                  <div className="grid grid-cols-3 gap-2 text-[11px] font-mono pt-2 border-t border-slate-200 dark:border-zinc-800">
                    <div><span className="text-slate-500 block">Latency</span>{r.latency_ms.toFixed(1)} ms</div>
                    <div><span className="text-slate-500 block">Tokens</span>{r.input_tokens}/{r.output_tokens}</div>
                    <div><span className="text-slate-500 block">Est. Cost</span>${r.estimated_cost_usd.toFixed(6)}</div>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {Object.entries(r.metric_provenance || {}).map(([k, v]) => (
                      <Badge key={k} variant="demo">{k}: {v}</Badge>
                    ))}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
