import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Coins,
  Cpu,
  Database,
  Sparkles,
  Stethoscope,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, EmptyState, PageHeader, StatCard } from '../components/ui';

interface AnalyticsSummary {
  prompts_analyzed: number;
  evaluation_runs: number;
  experiments_count: number;
  datasets_count: number;
  available_models: number;
  avg_evaluation_score: number | null;
  token_consumption: number;
  estimated_cost_usd: number;
  request_volume: number;
  error_rate: number;
  cache_hit_rate: number;
  model_usage: { model: string; count: number }[];
  recent_experiments: {
    id: string;
    name: string;
    status: string;
    execution_mode: string;
    is_builtin: boolean;
    overall_score: number;
    pass_rate: number;
    created_at: string;
  }[];
  execution_mode: string;
}

export function DashboardPage() {
  const { data, isLoading } = useQuery({
    queryKey: ['analytics-summary'],
    queryFn: () => apiFetch<AnalyticsSummary>('/api/v1/analytics/summary'),
  });

  const providersQuery = useQuery({
    queryKey: ['providers'],
    queryFn: () => apiFetch<{ providers: { id: string; display_name: string; has_session_key: boolean; circuit_breaker: { state: string } }[] }>('/api/v1/providers'),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Engineering Overview"
        description="Live metrics from your session analyses, evaluations, and benchmark experiments."
        badge={<Badge variant="demo">{isLoading ? 'Loading…' : `${data?.datasets_count ?? 10} Datasets Ready`}</Badge>}
        actions={
          <>
            <Link to="/prompt-doctor">
              <Button size="sm"><Stethoscope className="w-3.5 h-3.5" /> Analyze Prompt</Button>
            </Link>
            <Link to="/optimizer">
              <Button variant="secondary" size="sm"><Sparkles className="w-3.5 h-3.5" /> Optimize</Button>
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Prompts Analyzed"
          value={data?.prompts_analyzed ?? 0}
          sub="Session Prompt Doctor runs"
          icon={<Stethoscope className="w-4 h-4" />}
          accent="indigo"
        />
        <StatCard
          label="Avg Eval Score"
          value={data?.avg_evaluation_score != null ? `${(data.avg_evaluation_score * 100).toFixed(1)}%` : '—'}
          sub={data?.evaluation_runs ? `${data.evaluation_runs} session evals` : 'From baseline recorded suite'}
          icon={<CheckCircle2 className="w-4 h-4" />}
          accent="emerald"
        />
        <StatCard
          label="Tokens Processed"
          value={(data?.token_consumption ?? 0).toLocaleString()}
          sub={`Cache hit rate ${((data?.cache_hit_rate ?? 0) * 100).toFixed(1)}%`}
          icon={<Cpu className="w-4 h-4" />}
          accent="amber"
        />
        <StatCard
          label="Est. Inference Cost"
          value={`$${(data?.estimated_cost_usd ?? 0).toFixed(5)}`}
          sub={`Error rate ${((data?.error_rate ?? 0) * 100).toFixed(1)}%`}
          icon={<Coins className="w-4 h-4" />}
          accent="slate"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="p-5 lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-indigo-500" />
              Recent Experiments
            </h2>
            <Link to="/benchmarks" className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline">
              View Benchmarks →
            </Link>
          </div>
          {!data?.recent_experiments?.length ? (
            <EmptyState
              title="No experiments yet"
              description="Run an evaluation or benchmark experiment to populate real metrics here."
              icon={<Database className="w-8 h-8" />}
              action={<Link to="/benchmarks"><Button size="sm">Launch Benchmark</Button></Link>}
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-sm">
                <thead>
                  <tr className="text-left text-xs text-slate-500 dark:text-zinc-400 border-b border-slate-200 dark:border-zinc-800">
                    <th className="pb-2 font-medium">Experiment</th>
                    <th className="pb-2 font-medium">Mode</th>
                    <th className="pb-2 font-medium">Status</th>
                    <th className="pb-2 font-medium text-right">Score</th>
                    <th className="pb-2 font-medium text-right">Pass Rate</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-zinc-800/70">
                  {data.recent_experiments.map((exp) => (
                    <tr key={exp.id}>
                      <td className="py-2.5 font-medium">{exp.name}</td>
                      <td className="py-2.5"><Badge variant="demo">{exp.execution_mode}</Badge></td>
                      <td className="py-2.5">
                        <Badge variant={exp.status === 'completed' ? 'success' : exp.status === 'failed' ? 'danger' : 'warning'}>
                          {exp.status}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-right font-mono">{(exp.overall_score * 100).toFixed(1)}%</td>
                      <td className="py-2.5 text-right font-mono">{(exp.pass_rate * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="p-5 space-y-4">
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-500" />
            Provider Readiness
          </h2>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {(providersQuery.data?.providers || []).map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between text-xs py-1.5 border-b border-slate-100 dark:border-zinc-800/60 last:border-0"
              >
                <span className="font-medium truncate">{p.display_name}</span>
                {p.id === 'demo' ? (
                  <Badge variant="demo">Ready</Badge>
                ) : p.has_session_key ? (
                  <Badge variant="success">Key Set</Badge>
                ) : (
                  <Badge variant="neutral">{p.circuit_breaker.state}</Badge>
                )}
              </div>
            ))}
          </div>
        </Card>
      </div>

      {data?.model_usage && data.model_usage.length > 0 && (
        <Card className="p-5 space-y-3">
          <h2 className="text-sm font-semibold">Session Request Volume by Engine</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.model_usage}>
                <CartesianGrid strokeDasharray="3 3" stroke="#27272a" opacity={0.25} />
                <XAxis dataKey="model" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#6366f1" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}
    </div>
  );
}
