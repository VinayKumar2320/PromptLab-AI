import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { Download, Play } from 'lucide-react';
import { apiFetch, getApiBase, getSessionId } from '../services/api';
import { DatasetSummary, ExperimentSummary } from '../types/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

interface ExperimentDetail {
  id: string;
  name: string;
  status: string;
  execution_mode: string;
  progress_completed: number;
  progress_total: number;
  total_tokens: number;
  total_cost_usd: number;
  summary: {
    overall?: { mean: number; pass_rate: number; p50_latency_ms: number; p95_latency_ms: number };
    by_model?: {
      key: string;
      avg_score: number;
      pass_rate: number;
      p50_latency_ms: number;
      p95_latency_ms: number;
      cost_per_request_usd: number;
      total_tokens: number;
      error_rate: number;
      pareto_cost?: boolean;
    }[];
  };
}

export function BenchmarksPage() {
  const qc = useQueryClient();
  const [selectedExpId, setSelectedExpId] = useState<string | null>(null);
  const [expName, setExpName] = useState('Demo Multi-Model Comparison');
  const [launching, setLaunching] = useState(false);

  const listQuery = useQuery({
    queryKey: ['experiments'],
    queryFn: () => apiFetch<{ experiments: ExperimentSummary[] }>('/api/v1/experiments'),
    refetchInterval: 4000,
  });

  const datasetsQuery = useQuery({
    queryKey: ['datasets'],
    queryFn: () => apiFetch<{ datasets: DatasetSummary[] }>('/api/v1/datasets'),
  });

  const activeId = selectedExpId || listQuery.data?.experiments[0]?.id || null;

  const detailQuery = useQuery({
    queryKey: ['experiment-detail', activeId],
    queryFn: () => apiFetch<ExperimentDetail>(`/api/v1/experiments/${activeId}`),
    enabled: Boolean(activeId),
    refetchInterval: (q) => (q.state.data?.status === 'running' || q.state.data?.status === 'queued' ? 1500 : false),
  });

  const launchExperiment = async () => {
    const builtinIds = (datasetsQuery.data?.datasets || []).filter((d) => d.is_builtin).slice(0, 4).map((d) => d.id);
    if (!builtinIds.length) return;
    setLaunching(true);
    try {
      const res = await apiFetch<{ id: string }>('/api/v1/experiments', {
        method: 'POST',
        body: JSON.stringify({
          name: expName,
          prompts: [{ label: 'hardened-v2', content: 'Follow instructions for {{email}} {{text}} {{question}}.' }],
          models: [
            { provider: 'demo', model_id: 'recorded-frontier-demo' },
            { provider: 'demo', model_id: 'recorded-balanced-demo' },
            { provider: 'demo', model_id: 'recorded-fast-demo' },
          ],
          dataset_ids: builtinIds,
          repeats: 1,
          max_concurrency: 4,
        }),
      });
      setSelectedExpId(res.id);
      qc.invalidateQueries({ queryKey: ['experiments'] });
    } finally {
      setLaunching(false);
    }
  };

  const exportReport = async (id: string, fmt: string) => {
    const res = await fetch(`${getApiBase()}/api/v1/experiments/${id}/export?format=${fmt}`, {
      headers: { 'X-Session-Id': getSessionId() },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `benchmark-${id.slice(0, 8)}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const byModel = detailQuery.data?.summary?.by_model || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Automated Benchmarks"
        description="Asynchronous experiment scheduler comparing accuracy, latency, token consumption, cost, and Pareto frontiers."
        badge={<Badge variant="demo">Recorded Demo Responses Labeled</Badge>}
      />

      <Card className="p-4 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
        <input
          value={expName}
          onChange={(e) => setExpName(e.target.value)}
          className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm"
        />
        <Button onClick={launchExperiment} disabled={launching}>
          <Play className="w-4 h-4" />
          {launching ? 'Starting…' : 'Run Async Demo Experiment'}
        </Button>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        <div className="space-y-2.5">
          {(listQuery.data?.experiments || []).map((e) => (
            <button
              key={e.id}
              onClick={() => setSelectedExpId(e.id)}
              className={`w-full text-left rounded-xl border p-3.5 space-y-1 transition-colors ${
                activeId === e.id
                  ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                  : 'border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900/70'
              }`}
            >
              <div className="text-xs font-semibold truncate">{e.name}</div>
              <div className="flex items-center justify-between">
                <Badge variant={e.status === 'completed' ? 'success' : 'warning'}>{e.status}</Badge>
                <span className="text-[11px] font-mono">{(e.pass_rate * 100).toFixed(0)}% pass</span>
              </div>
              <div className="text-[10px] font-mono text-slate-500">{e.progress_completed}/{e.progress_total} runs · {e.execution_mode}</div>
            </button>
          ))}
        </div>

        <div className="lg:col-span-3 space-y-6">
          {detailQuery.data && (
            <>
              <Card className="p-5 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold">{detailQuery.data.name}</h2>
                    <p className="text-xs text-slate-500">
                      Mode: <strong>{detailQuery.data.execution_mode}</strong> · Progress: {detailQuery.data.progress_completed}/{detailQuery.data.progress_total}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button variant="secondary" size="sm" onClick={() => exportReport(detailQuery.data!.id, 'csv')}>
                      <Download className="w-3.5 h-3.5" /> CSV
                    </Button>
                    <Button variant="secondary" size="sm" onClick={() => exportReport(detailQuery.data!.id, 'html')}>
                      <Download className="w-3.5 h-3.5" /> HTML Report
                    </Button>
                  </div>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
                  <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                    <span className="text-slate-500 block font-sans">Mean Score</span>
                    <span className="text-lg font-bold text-indigo-500">{((detailQuery.data.summary?.overall?.mean || 0) * 100).toFixed(1)}%</span>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                    <span className="text-slate-500 block font-sans">Pass Rate</span>
                    <span className="text-lg font-bold text-emerald-500">{((detailQuery.data.summary?.overall?.pass_rate || 0) * 100).toFixed(1)}%</span>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                    <span className="text-slate-500 block font-sans">P95 Latency</span>
                    <span className="text-lg font-bold">{(detailQuery.data.summary?.overall?.p95_latency_ms || 0).toFixed(0)} ms</span>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                    <span className="text-slate-500 block font-sans">Total Cost</span>
                    <span className="text-lg font-bold">${detailQuery.data.total_cost_usd.toFixed(6)}</span>
                  </div>
                </div>
              </Card>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Card className="p-4 space-y-2">
                  <h3 className="text-xs font-semibold">Accuracy by Model</h3>
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={byModel}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#27272a" opacity={0.25} />
                        <XAxis dataKey="key" tick={{ fontSize: 10 }} />
                        <YAxis domain={[0, 1]} tick={{ fontSize: 10 }} />
                        <Tooltip />
                        <Bar dataKey="avg_score" name="Avg Score" fill="#6366f1" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </Card>

                <Card className="p-4 space-y-2">
                  <h3 className="text-xs font-semibold">Accuracy vs. Latency (Pareto View)</h3>
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart>
                        <CartesianGrid strokeDasharray="3 3" stroke="#27272a" opacity={0.25} />
                        <XAxis type="number" dataKey="p50_latency_ms" name="P50 Latency (ms)" tick={{ fontSize: 10 }} />
                        <YAxis type="number" dataKey="avg_score" name="Score" domain={[0, 1]} tick={{ fontSize: 10 }} />
                        <ZAxis range={[80, 160]} />
                        <Tooltip />
                        <Scatter name="Models" data={byModel} fill="#10b981" />
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                </Card>
              </div>

              <Card className="p-5 overflow-x-auto">
                <h3 className="text-sm font-semibold mb-3">Model Comparison Matrix</h3>
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-slate-500 border-b border-slate-200 dark:border-zinc-800">
                      <th className="pb-2">Model</th>
                      <th className="pb-2 text-right">Avg Score</th>
                      <th className="pb-2 text-right">Pass Rate</th>
                      <th className="pb-2 text-right">P50 ms</th>
                      <th className="pb-2 text-right">P95 ms</th>
                      <th className="pb-2 text-right">$/Req</th>
                      <th className="pb-2 text-center">Pareto Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-zinc-800/60 font-mono">
                    {byModel.map((m) => (
                      <tr key={m.key}>
                        <td className="py-2 font-medium">{m.key}</td>
                        <td className="py-2 text-right">{(m.avg_score * 100).toFixed(1)}%</td>
                        <td className="py-2 text-right">{(m.pass_rate * 100).toFixed(1)}%</td>
                        <td className="py-2 text-right">{m.p50_latency_ms.toFixed(0)}</td>
                        <td className="py-2 text-right">{m.p95_latency_ms.toFixed(0)}</td>
                        <td className="py-2 text-right">${m.cost_per_request_usd.toFixed(6)}</td>
                        <td className="py-2 text-center">{m.pareto_cost ? <Badge variant="success">Optimal</Badge> : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
