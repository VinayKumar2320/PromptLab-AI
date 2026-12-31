import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, Lock } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Card, EmptyState, PageHeader } from '../components/ui';

interface TraceItem {
  id: string;
  trace_id: string;
  endpoint: string;
  provider: string;
  model_id: string;
  status_code: number;
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  cache_hit: boolean;
  content_logged: boolean;
  routing_summary: string | null;
  spans: { span_id: string; name: string; duration_ms: number; status: string }[];
  created_at: string;
}

export function ObservabilityPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const { data } = useQuery({
    queryKey: ['traces'],
    queryFn: () => apiFetch<{ traces: TraceItem[] }>('/api/v1/observability/traces'),
    refetchInterval: 5000,
  });

  const traces = data?.traces || [];
  const active = traces.find((t) => t.id === selected) || traces[0];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Observability & Trace Explorer"
        description="OpenTelemetry-compatible request lifecycle traces. Raw prompt/response content is NOT logged by default."
        badge={<Badge variant="success"><Lock className="w-3 h-3" /> Privacy-First Default</Badge>}
      />

      {traces.length === 0 ? (
        <EmptyState
          title="No traces recorded in this session yet"
          description="Analyze a prompt, run an evaluation, or test the router to inspect live OpenTelemetry-compatible spans here."
          icon={<Activity className="w-8 h-8" />}
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="space-y-2 max-h-[560px] overflow-y-auto pr-1">
            {traces.map((t) => (
              <button
                key={t.id}
                onClick={() => setSelected(t.id)}
                className={`w-full text-left rounded-xl border p-3 space-y-1 transition-colors ${
                  active?.id === t.id ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10' : 'border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900/70'
                }`}
              >
                <div className="flex items-center justify-between text-xs font-mono">
                  <span className="truncate font-semibold">{t.endpoint}</span>
                  <Badge variant={t.status_code < 400 ? 'success' : 'danger'}>{t.status_code}</Badge>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500 font-mono">
                  <span>{t.model_id}</span>
                  <span>{t.duration_ms.toFixed(1)} ms</span>
                </div>
              </button>
            ))}
          </div>

          {active && (
            <Card className="lg:col-span-2 p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold font-mono">{active.endpoint}</h2>
                  <div className="text-[11px] font-mono text-slate-500">Trace ID: {active.trace_id}</div>
                </div>
                <div className="flex gap-1.5">
                  <Badge variant={active.cache_hit ? 'success' : 'neutral'}>{active.cache_hit ? 'CACHE HIT' : 'CACHE MISS'}</Badge>
                  <Badge variant={active.content_logged ? 'warning' : 'info'}>
                    {active.content_logged ? 'Content Logged' : 'Redacted Metadata Only'}
                  </Badge>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3 text-xs font-mono">
                <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                  <span className="text-slate-500 block font-sans">Duration</span>{active.duration_ms.toFixed(2)} ms
                </div>
                <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                  <span className="text-slate-500 block font-sans">Tokens (in/out)</span>{active.input_tokens}/{active.output_tokens}
                </div>
                <div className="p-3 rounded-lg bg-slate-50 dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800">
                  <span className="text-slate-500 block font-sans">Cost</span>${active.cost_usd.toFixed(6)}
                </div>
              </div>

              <div className="space-y-2">
                <h3 className="text-xs font-semibold">Span Waterfall</h3>
                {(active.spans || []).map((sp) => (
                  <div key={sp.span_id} className="space-y-1">
                    <div className="flex justify-between text-xs font-mono">
                      <span>{sp.name}</span>
                      <span>{sp.duration_ms.toFixed(2)} ms</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${sp.status === 'ok' ? 'bg-indigo-500' : 'bg-rose-500'}`}
                        style={{ width: `${Math.max(6, Math.min(100, (sp.duration_ms / Math.max(active.duration_ms, 1)) * 100))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
              {active.routing_summary && (
                <div className="text-xs bg-slate-50 dark:bg-zinc-950 p-3 rounded-lg border border-slate-200 dark:border-zinc-800">
                  <strong>Routing Rationale:</strong> {active.routing_summary}
                </div>
              )}
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
