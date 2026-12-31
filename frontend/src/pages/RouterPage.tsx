import { useState } from 'react';
import { Route, ShieldAlert, Zap } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

interface RoutingDecisionResp {
  selected_provider: string;
  selected_model: string;
  display_name: string;
  strategy: string;
  task_complexity: string;
  complexity_score: number;
  sensitive_data_detected: boolean;
  estimated_cost_usd: number;
  estimated_savings_usd: number;
  avg_latency_ms: number;
  fallback_triggered: boolean;
  rationale: string;
  ranked_candidates: { provider: string; model: string; score: number; estimated_cost_usd: number; avg_latency_ms: number }[];
  rejected_alternatives: { provider: string; model: string; reason: string; estimated_cost_usd: number }[];
}

export function RouterPage() {
  const [prompt, setPrompt] = useState('Architect a distributed cache with circuit breakers and compare consistency trade-offs.');
  const [strategy, setStrategy] = useState('balanced');
  const [requireJson, setRequireJson] = useState(false);
  const [preferLocal, setPreferLocal] = useState(false);
  const [privacyStrict, setPrivacyStrict] = useState(false);
  const [maxLatency, setMaxLatency] = useState<string>('');
  const [decision, setDecision] = useState<RoutingDecisionResp | null>(null);
  const [execResult, setExecResult] = useState<{ cache_hit: boolean; cache_type: string; output: string } | null>(null);
  const [loading, setLoading] = useState(false);

  const simulate = async () => {
    setLoading(true);
    setExecResult(null);
    try {
      const res = await apiFetch<RoutingDecisionResp>('/api/v1/router/simulate', {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          strategy,
          require_json_schema: requireJson,
          prefer_local: preferLocal,
          privacy_strict: privacyStrict,
          max_latency_ms: maxLatency ? Number(maxLatency) : null,
        }),
      });
      setDecision(res);
    } finally {
      setLoading(false);
    }
  };

  const executeLive = async () => {
    setLoading(true);
    try {
      const res = await apiFetch<{ decision: RoutingDecisionResp; cache_hit: boolean; cache_type: string; output: string }>(
        '/api/v1/router/execute',
        {
          method: 'POST',
          body: JSON.stringify({ prompt, strategy, require_json_schema: requireJson, prefer_local: preferLocal, privacy_strict: privacyStrict }),
        }
      );
      setDecision(res.decision);
      setExecResult({ cache_hit: res.cache_hit, cache_type: res.cache_type, output: res.output });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Intelligent Model Router"
        description="Policy-based gateway (/v1/chat/completions) with circuit breakers, session-isolated caching, PII detection, and explainable routing."
        badge={<Badge variant="demo">Simulation & Gateway Execute</Badge>}
      />

      <Card className="p-5 space-y-4">
        <textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          rows={3}
          className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-3 text-sm font-mono"
        />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            <option value="balanced">Balanced</option>
            <option value="lowest_cost">Lowest Cost</option>
            <option value="lowest_latency">Lowest Latency</option>
            <option value="highest_quality">Highest Quality</option>
            <option value="local_first">Local-Model First</option>
          </select>
          <input
            type="number"
            value={maxLatency}
            onChange={(e) => setMaxLatency(e.target.value)}
            placeholder="Max Latency SLA (ms)"
            className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm font-mono"
          />
          <label className="flex items-center gap-2 px-2"><input type="checkbox" checked={requireJson} onChange={(e) => setRequireJson(e.target.checked)} /> Require JSON Schema</label>
          <label className="flex items-center gap-2 px-2"><input type="checkbox" checked={privacyStrict} onChange={(e) => setPrivacyStrict(e.target.checked)} /> Privacy Strict (Local/Demo)</label>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={simulate} disabled={loading}><Route className="w-4 h-4" /> Simulate Routing</Button>
          <Button variant="secondary" onClick={executeLive} disabled={loading}><Zap className="w-4 h-4" /> Execute Gateway (Cached)</Button>
          <label className="flex items-center gap-2 text-xs ml-2"><input type="checkbox" checked={preferLocal} onChange={(e) => setPreferLocal(e.target.checked)} /> Prefer Local</label>
        </div>
      </Card>

      {decision && (
        <div className="space-y-4">
          <Card className="p-5 space-y-3 border-indigo-500/40">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs uppercase tracking-wider text-slate-500">Selected Route</div>
                <div className="text-xl font-bold font-mono text-indigo-500">{decision.selected_provider}/{decision.selected_model}</div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Badge variant="info">Complexity: {decision.task_complexity}</Badge>
                {decision.sensitive_data_detected && <Badge variant="danger"><ShieldAlert className="w-3 h-3" /> Sensitive Data Detected</Badge>}
                {decision.fallback_triggered && <Badge variant="warning">Fallback Triggered</Badge>}
              </div>
            </div>
            <p className="text-sm text-slate-600 dark:text-zinc-300">{decision.rationale}</p>
            <div className="grid grid-cols-3 gap-3 text-xs font-mono pt-2 border-t border-slate-200 dark:border-zinc-800">
              <div><span className="text-slate-500 block font-sans">Est. Cost</span>${decision.estimated_cost_usd.toFixed(6)}</div>
              <div><span className="text-slate-500 block font-sans">Est. Savings</span>${decision.estimated_savings_usd.toFixed(6)}</div>
              <div><span className="text-slate-500 block font-sans">Avg Latency</span>{decision.avg_latency_ms.toFixed(0)} ms</div>
            </div>
          </Card>

          {execResult && (
            <Card className="p-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold">Gateway Response</span>
                <Badge variant={execResult.cache_hit ? 'success' : 'neutral'}>Cache: {execResult.cache_hit ? `HIT (${execResult.cache_type})` : execResult.cache_type}</Badge>
              </div>
              <pre className="text-xs font-mono bg-slate-950 text-zinc-100 p-3 rounded-lg whitespace-pre-wrap">{execResult.output}</pre>
            </Card>
          )}

          <Card className="p-5 space-y-3">
            <h3 className="text-sm font-semibold">Rejected Alternatives ({decision.rejected_alternatives.length})</h3>
            <div className="space-y-2">
              {decision.rejected_alternatives.map((alt, idx) => (
                <div key={`${alt.provider}-${alt.model}-${idx}`} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs p-2.5 rounded-lg border border-slate-200 dark:border-zinc-800">
                  <span className="font-mono font-medium">{alt.provider}/{alt.model}</span>
                  <span className="text-slate-500 dark:text-zinc-400">{alt.reason}</span>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
