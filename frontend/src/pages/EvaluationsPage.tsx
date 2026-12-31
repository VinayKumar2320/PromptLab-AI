import { useState } from 'react';
import { CheckCircle2, Play, XCircle } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

const AVAILABLE_EVALUATORS = [
  'case_insensitive_match',
  'exact_match',
  'substring',
  'json_valid',
  'numeric_tolerance',
  'length_compliance',
  'semantic_similarity',
  'context_grounding',
  'rubric_judge',
];

interface EvalResultResponse {
  id: string;
  overall_score: number;
  pass_rate: number;
  statistics: Record<string, unknown>;
  results: {
    id: string;
    output: string;
    expected_output: string;
    score: number;
    passed: boolean;
    evaluator_results: { evaluator: string; kind: string; score: number; passed: boolean; explanation: string }[];
  }[];
}

export function EvaluationsPage() {
  const [name, setName] = useState('JSON & Grounding Quick Eval');
  const [outputText, setOutputText] = useState('{"service":"api-gateway","severity":"high","latency_ms":950}');
  const [expectedText, setExpectedText] = useState('{"service":"api-gateway","severity":"high","latency_ms":950}');
  const [contextText, setContextText] = useState('api-gateway recorded high latency of 950ms during spike.');
  const [selectedEvals, setSelectedEvals] = useState<string[]>(['json_valid', 'semantic_similarity', 'context_grounding']);
  const [res, setRes] = useState<EvalResultResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const toggleEval = (ev: string) => {
    setSelectedEvals((prev) => (prev.includes(ev) ? prev.filter((x) => x !== ev) : [...prev, ev]));
  };

  const runEval = async () => {
    setLoading(true);
    try {
      const data = await apiFetch<EvalResultResponse>('/api/v1/evaluations', {
        method: 'POST',
        body: JSON.stringify({
          name,
          evaluators: selectedEvals,
          cases: [
            {
              id: 'EVAL-01',
              output: outputText,
              expected_output: expectedText,
              reference_context: contextText,
              criteria: { evaluators: selectedEvals, min_words: 1, max_words: 200 },
            },
          ],
        }),
      });
      setRes(data);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Evaluation Engine"
        description="Run deterministic, semantic TF-IDF, and heuristic rubric evaluators with custom metric selection and statistical aggregation."
        badge={<Badge variant="demo">Zero API Key Required</Badge>}
      />

      <Card className="p-5 space-y-4">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-medium"
        />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <label className="space-y-1 text-xs">
            <span className="font-semibold">Model / Candidate Output</span>
            <textarea value={outputText} onChange={(e) => setOutputText(e.target.value)} rows={4} className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-2.5 font-mono" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-semibold">Expected Output</span>
            <textarea value={expectedText} onChange={(e) => setExpectedText(e.target.value)} rows={4} className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-2.5 font-mono" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-semibold">Reference Context (Optional)</span>
            <textarea value={contextText} onChange={(e) => setContextText(e.target.value)} rows={4} className="w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 p-2.5 font-mono" />
          </label>
        </div>

        <div className="space-y-2">
          <div className="text-xs font-semibold">Active Evaluators</div>
          <div className="flex flex-wrap gap-2">
            {AVAILABLE_EVALUATORS.map((ev) => {
              const active = selectedEvals.includes(ev);
              return (
                <button
                  key={ev}
                  onClick={() => toggleEval(ev)}
                  className={`px-2.5 py-1 rounded-full border text-xs font-mono transition-colors ${
                    active
                      ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-500/20 text-indigo-700 dark:text-indigo-200'
                      : 'border-slate-200 dark:border-zinc-700 text-slate-500'
                  }`}
                >
                  {ev}
                </button>
              );
            })}
          </div>
        </div>

        <Button onClick={runEval} disabled={loading || selectedEvals.length === 0}>
          <Play className="w-4 h-4" />
          {loading ? 'Evaluating…' : 'Run Evaluation'}
        </Button>
      </Card>

      {res && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <Card className="p-4">
              <div className="text-xs text-slate-500">Weighted Score</div>
              <div className="text-2xl font-bold font-mono text-indigo-500">{(res.overall_score * 100).toFixed(1)}%</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">Pass Rate</div>
              <div className="text-2xl font-bold font-mono text-emerald-500">{(res.pass_rate * 100).toFixed(0)}%</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">95% CI</div>
              <div className="text-sm font-bold font-mono mt-2">
                [{(Number(res.statistics.ci_95_low || 0)).toFixed(2)}, {(Number(res.statistics.ci_95_high || 0)).toFixed(2)}]
              </div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-slate-500">Std Dev</div>
              <div className="text-2xl font-bold font-mono">{Number(res.statistics.std_dev || 0).toFixed(3)}</div>
            </Card>
          </div>

          <Card className="p-5 space-y-3">
            <h2 className="text-sm font-semibold">Evaluator Breakdown</h2>
            {res.results[0]?.evaluator_results.map((item) => (
              <div key={item.evaluator} className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-lg border border-slate-200 dark:border-zinc-800">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    {item.passed ? <CheckCircle2 className="w-4 h-4 text-emerald-500" /> : <XCircle className="w-4 h-4 text-rose-500" />}
                    <span className="font-mono text-xs font-semibold">{item.evaluator}</span>
                    <Badge variant={item.kind === 'deterministic' ? 'success' : item.kind === 'semantic_tfidf' ? 'info' : 'warning'}>
                      {item.kind}
                    </Badge>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-zinc-400">{item.explanation}</p>
                </div>
                <div className="font-mono text-sm font-bold">{(item.score * 100).toFixed(1)}%</div>
              </div>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
}
