import { useState } from 'react';
import { CheckCircle2, FlaskConical, XCircle } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, CopyButton, PageHeader } from '../components/ui';

const GH_WORKFLOW_SNIPPET = `# .github/workflows/prompt-regression.yml
name: Prompt Regression Gate
on: [pull_request]
jobs:
  eval:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install promptlab-ai
      - run: promptlab evaluate --config examples/promptlab.yaml
      - run: promptlab regression --baseline baseline.json --candidate candidate.json`;

interface RegResult {
  passed: boolean;
  status: string;
  checks: { metric: string; actual: number; threshold: string; passed: boolean }[];
}

export function RegressionPage() {
  const [minAcc, setMinAcc] = useState(0.75);
  const [maxLat, setMaxLat] = useState(2000);
  const [maxTokPct, setMaxTokPct] = useState(25);
  const [candAcc, setCandAcc] = useState(0.84);
  const [candLat, setCandLat] = useState(640);
  const [candTok, setCandTok] = useState(1120);
  const [result, setResult] = useState<RegResult | null>(null);

  const runCheck = async () => {
    const res = await apiFetch<RegResult>('/api/v1/regression/run', {
      method: 'POST',
      body: JSON.stringify({
        baseline_metrics: { accuracy: 0.80, pass_rate: 0.80, p95_latency_ms: 850, total_tokens: 1000 },
        candidate_metrics: { accuracy: candAcc, pass_rate: candAcc, p95_latency_ms: candLat, total_tokens: candTok },
        thresholds: { min_accuracy: minAcc, min_pass_rate: minAcc, max_p95_latency_ms: maxLat, max_token_increase_pct: maxTokPct },
      }),
    });
    setResult(res);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Regression Tests & CI/CD Gates"
        description="Define accuracy, latency, and token regression thresholds to block degraded prompts in pull requests."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="p-5 space-y-4">
          <h2 className="text-sm font-semibold">Threshold Gate Simulator</h2>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="space-y-1"><span>Min Accuracy</span><input type="number" step="0.01" value={minAcc} onChange={(e) => setMinAcc(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
            <label className="space-y-1"><span>Candidate Accuracy</span><input type="number" step="0.01" value={candAcc} onChange={(e) => setCandAcc(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
            <label className="space-y-1"><span>Max P95 Latency (ms)</span><input type="number" value={maxLat} onChange={(e) => setMaxLat(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
            <label className="space-y-1"><span>Candidate P95 (ms)</span><input type="number" value={candLat} onChange={(e) => setCandLat(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
            <label className="space-y-1"><span>Max Token Increase (%)</span><input type="number" value={maxTokPct} onChange={(e) => setMaxTokPct(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
            <label className="space-y-1"><span>Candidate Tokens (base 1000)</span><input type="number" value={candTok} onChange={(e) => setCandTok(Number(e.target.value))} className="w-full rounded border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 font-mono" /></label>
          </div>
          <Button onClick={runCheck}><FlaskConical className="w-4 h-4" /> Run Regression Gate</Button>

          {result && (
            <div className="space-y-2 pt-3 border-t border-slate-200 dark:border-zinc-800">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold">Gate Result:</span>
                <Badge variant={result.passed ? 'success' : 'danger'}>{result.status}</Badge>
              </div>
              {result.checks.map((c) => (
                <div key={c.metric} className="flex items-center justify-between text-xs font-mono p-2 rounded bg-slate-50 dark:bg-zinc-950">
                  <span className="flex items-center gap-1.5">
                    {c.passed ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" /> : <XCircle className="w-3.5 h-3.5 text-rose-500" />}
                    {c.metric}
                  </span>
                  <span>{c.actual} ({c.threshold})</span>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">GitHub Actions CI Integration</h2>
            <CopyButton text={GH_WORKFLOW_SNIPPET} />
          </div>
          <pre className="text-xs font-mono bg-slate-950 text-zinc-200 p-4 rounded-lg overflow-x-auto leading-relaxed">
            {GH_WORKFLOW_SNIPPET}
          </pre>
        </Card>
      </div>
    </div>
  );
}
