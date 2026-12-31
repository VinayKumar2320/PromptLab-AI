import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { Sparkles } from 'lucide-react';
import { apiFetch } from '../services/api';
import { DatasetSummary, OptimizeResponse } from '../types/api';
import { Badge, Button, Card, CopyButton, PageHeader } from '../components/ui';

const MODES = [
  { id: 'balanced', label: 'Balanced Performance' },
  { id: 'max_accuracy', label: 'Maximum Accuracy' },
  { id: 'min_tokens', label: 'Minimum Token Usage' },
  { id: 'min_latency', label: 'Minimum Latency' },
  { id: 'min_cost', label: 'Minimum Estimated Cost' },
  { id: 'structured_reliability', label: 'Structured Output Reliability' },
  { id: 'security_robustness', label: 'Security & Robustness' },
];

export function OptimizerPage() {
  const [prompt, setPrompt] = useState('Classify this email {{email}} into the right category.');
  const [taskType, setTaskType] = useState('classification');
  const [mode, setMode] = useState('balanced');
  const [algorithm, setAlgorithm] = useState('beam');
  const [datasetId, setDatasetId] = useState('');
  const [iterations, setIterations] = useState(3);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<OptimizeResponse | null>(null);
  const [error, setError] = useState('');

  const datasetsQuery = useQuery({
    queryKey: ['datasets'],
    queryFn: () => apiFetch<{ datasets: DatasetSummary[] }>('/api/v1/datasets'),
  });

  const runOptimize = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiFetch<OptimizeResponse>('/api/v1/prompts/optimize', {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          task_type: taskType,
          mode,
          algorithm,
          max_iterations: iterations,
          dataset_id: datasetId || null,
        }),
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Optimization failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Prompt Optimizer"
        description="Search-based prompt optimization with greedy, beam, and evolutionary search, dev/test split, and Pareto-front analysis."
        badge={<Badge variant="demo">Deterministic Proxy Mode</Badge>}
      />

      <Card className="p-5 space-y-4">
        <textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          rows={3}
          className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-3 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
          placeholder="Enter baseline prompt..."
        />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <select value={taskType} onChange={(e) => setTaskType(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            {['classification', 'extraction', 'summarization', 'qa', 'math', 'json', 'general'].map((t) => (
              <option key={t} value={t}>Task: {t}</option>
            ))}
          </select>
          <select value={mode} onChange={(e) => setMode(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            {MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
          <select value={algorithm} onChange={(e) => setAlgorithm(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            <option value="beam">Beam Search</option>
            <option value="greedy">Greedy Search</option>
            <option value="evolutionary">Evolutionary Search</option>
          </select>
          <select value={datasetId} onChange={(e) => setDatasetId(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
            <option value="">No dataset (structural only)</option>
            {(datasetsQuery.data?.datasets || []).map((d) => (
              <option key={d.id} value={d.id}>{d.name} ({d.case_count})</option>
            ))}
          </select>
          <div className="flex items-center gap-2">
            <input
              type="number"
              min={1}
              max={6}
              value={iterations}
              onChange={(e) => setIterations(Number(e.target.value))}
              className="w-16 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-2 text-sm font-mono"
              aria-label="Iterations"
            />
            <Button className="flex-1" onClick={runOptimize} disabled={loading}>
              <Sparkles className="w-4 h-4" />
              {loading ? 'Running…' : 'Optimize'}
            </Button>
          </div>
        </div>
        {error && <p className="text-xs text-rose-500">{error}</p>}
      </Card>

      {result && (
        <div className="space-y-6">
          <div className="rounded-lg border border-sky-200 dark:border-sky-500/30 bg-sky-50 dark:bg-sky-500/10 p-3 text-xs text-sky-800 dark:text-sky-200">
            <strong>Provenance ({result.evaluation_provenance}):</strong> {result.provenance_note}
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card className="p-4">
              <div className="text-xs text-slate-500">Dev Score Delta</div>
              <div className="text-2xl font-bold font-mono text-emerald-500">
                {result.score_improvement >= 0 ? '+' : ''}{(result.score_improvement * 100).toFixed(1)}%
              </div>
              <div className="text-xs text-slate-500">{result.dev_case_count} dev / {result.test_case_count} test cases</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">Held-Out Test Delta</div>
              <div className="text-2xl font-bold font-mono text-indigo-500">
                {result.test_score_improvement >= 0 ? '+' : ''}{(result.test_score_improvement * 100).toFixed(1)}%
              </div>
              <div className="text-xs text-slate-500">Overfitting guard</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">Token Change</div>
              <div className="text-2xl font-bold font-mono">{result.token_delta >= 0 ? '+' : ''}{result.token_delta}</div>
              <div className="text-xs text-slate-500">{result.baseline.token_estimate} → {result.winner.token_estimate}</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">Pareto Candidates</div>
              <div className="text-2xl font-bold font-mono">{result.pareto_candidate_ids.length}</div>
              <div className="text-xs text-slate-500">of {result.candidates.length} evaluated</div>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold">Iteration History</h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={result.iteration_history}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#27272a" opacity={0.25} />
                    <XAxis dataKey="iteration" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="best_objective" name="Objective" stroke="#6366f1" strokeWidth={2} />
                    <Line type="monotone" dataKey="best_dev_score" name="Dev Score" stroke="#10b981" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5 space-y-3">
              <h2 className="text-sm font-semibold">Pareto Trade-off: Latency vs. Dev Score</h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart>
                    <CartesianGrid strokeDasharray="3 3" stroke="#27272a" opacity={0.25} />
                    <XAxis type="number" dataKey="estimated_latency_ms" name="Latency (ms)" tick={{ fontSize: 11 }} />
                    <YAxis type="number" dataKey="dev_score" name="Dev Score" domain={[0, 1]} tick={{ fontSize: 11 }} />
                    <ZAxis range={[60, 140]} />
                    <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                    <Scatter name="Dominated" data={result.candidates.filter((c) => !c.is_pareto)} fill="#64748b" />
                    <Scatter name="Pareto-Optimal" data={result.candidates.filter((c) => c.is_pareto)} fill="#10b981" />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <Card className="p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">Recommended Winner: {result.winner.id}</h2>
                <p className="text-xs text-slate-500 dark:text-zinc-400">{result.selection_rationale}</p>
              </div>
              <CopyButton text={result.winner.prompt} label="Copy Winner" />
            </div>
            <pre className="text-xs font-mono bg-slate-950 text-zinc-100 p-4 rounded-lg overflow-x-auto whitespace-pre-wrap">
              {result.winner.prompt}
            </pre>
          </Card>

          <Card className="p-5 space-y-3 overflow-x-auto">
            <h2 className="text-sm font-semibold">Ranked Candidates</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-slate-500 border-b border-slate-200 dark:border-zinc-800">
                  <th className="pb-2">ID</th>
                  <th className="pb-2">Strategies</th>
                  <th className="pb-2 text-right">Obj</th>
                  <th className="pb-2 text-right">Dev</th>
                  <th className="pb-2 text-right">Test</th>
                  <th className="pb-2 text-right">Tokens</th>
                  <th className="pb-2 text-right">$/1k Req</th>
                  <th className="pb-2 text-center">Pareto</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-zinc-800/60">
                {result.candidates.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 font-mono font-medium">{c.id}</td>
                    <td className="py-2 text-slate-500">{c.strategies.join(', ')}</td>
                    <td className="py-2 text-right font-mono">{c.objective_score.toFixed(3)}</td>
                    <td className="py-2 text-right font-mono">{c.dev_score.toFixed(3)}</td>
                    <td className="py-2 text-right font-mono">{c.test_score?.toFixed(3) ?? '—'}</td>
                    <td className="py-2 text-right font-mono">{c.token_estimate} ({c.token_delta >= 0 ? '+' : ''}{c.token_delta})</td>
                    <td className="py-2 text-right font-mono">${c.estimated_cost_per_1k_usd.toFixed(5)}</td>
                    <td className="py-2 text-center">{c.is_pareto ? <Badge variant="success">Optimal</Badge> : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>
      )}
    </div>
  );
}
