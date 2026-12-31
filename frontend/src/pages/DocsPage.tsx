import { BookOpen, Shield, Terminal } from 'lucide-react';
import { Card, PageHeader } from '../components/ui';

export function DocsPage() {
  return (
    <div className="space-y-6 max-w-4xl">
      <PageHeader
        title="Documentation"
        description="API reference, CLI commands, Python SDK usage, scoring methodology, and security architecture."
      />

      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold flex items-center gap-2">
          <Terminal className="w-4 h-4 text-indigo-500" /> CLI & Python SDK
        </h2>
        <pre className="text-xs font-mono bg-slate-950 text-zinc-200 p-4 rounded-lg overflow-x-auto">
{`# CLI commands
promptlab analyze prompt.txt --task classification
promptlab optimize prompt.txt --mode balanced --algorithm beam
promptlab evaluate --config examples/promptlab.yaml
promptlab regression --baseline baseline.json --candidate candidate.json
promptlab reliability prompt.txt

# Python SDK
from promptlab_sdk import PromptLabClient
client = PromptLabClient("http://127.0.0.1:8000")
report = client.analyze("Classify {{email}} into billing or support.", task_type="classification")
print(report["overall_score"], len(report["issues"]))`}
        </pre>
      </Card>

      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-emerald-500" /> Execution Modes & Metric Provenance
        </h2>
        <ul className="text-xs text-slate-600 dark:text-zinc-300 space-y-2 list-disc pl-5">
          <li><strong>Instant Demo:</strong> Runs real deterministic prompt analysis, real rule-based optimization, real deterministic/TF-IDF evaluations, and recorded baseline benchmarks — zero API key required.</li>
          <li><strong>Live BYOK Mode:</strong> Session-scoped credentials stored strictly in ephemeral server memory (never written to SQLite/PostgreSQL or logs).</li>
          <li><strong>Local Ollama Mode:</strong> Connects to your local <code>127.0.0.1:11434</code> daemon when running PromptLab AI locally on macOS/Linux/Windows.</li>
          <li><strong>Provenance Labels:</strong> Every response distinguishes <code>live_inference</code>, <code>local_ollama_inference</code>, <code>recorded_benchmark</code>, and <code>demo_deterministic_preview</code>.</li>
        </ul>
      </Card>

      <Card className="p-5 space-y-3">
        <h2 className="text-sm font-semibold flex items-center gap-2">
          <Shield className="w-4 h-4 text-amber-500" /> Security & Threat Model Summary
        </h2>
        <ul className="text-xs text-slate-600 dark:text-zinc-300 space-y-2 list-disc pl-5">
          <li><strong>Session Isolation:</strong> All mutable prompts, datasets, experiments, traces, and cache entries are keyed by validated <code>X-Session-Id</code>.</li>
          <li><strong>SSRF Protection:</strong> Outbound custom endpoint URLs block cloud metadata endpoints, credentials-in-URL, and private/loopback IP ranges in production mode.</li>
          <li><strong>Safe Templates:</strong> Only regex-based <code>{'{{variable}}'}</code> substitution is supported — zero Python/JS execution.</li>
          <li><strong>Secret Redaction:</strong> API key patterns are automatically stripped from errors, spans, and logs. Raw prompt/response logging is OFF by default.</li>
        </ul>
        <p className="text-xs pt-2">
          Interactive OpenAPI docs available at <a className="text-indigo-500 underline" href="/api/docs" target="_blank" rel="noreferrer">/api/docs</a>.
        </p>
      </Card>
    </div>
  );
}
