/**
 * Reproducible browser-engine (TypeScript standalone runtime) benchmark.
 * Bundles standalone TS modules via Vite's bundled esbuild and runs identical
 * workloads to scripts/run_benchmarks.py (zero external API calls).
 */
import { execSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '..');
const tmpOut = path.join(root, 'benchmarks', 'results', '.tmp_browser_bench.mjs');

const entryCode = `
import { analyzePromptBrowser } from './frontend/src/standalone/promptDoctor.ts';
import { evaluateSingleCaseBrowser } from './frontend/src/standalone/evaluators.ts';
import { optimizePromptBrowser } from './frontend/src/standalone/optimizer.ts';
import { simulateRoutingBrowser } from './frontend/src/standalone/router.ts';

function pct(vals, p) {
  const s = [...vals].sort((a, b) => a - b);
  return Number(s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))].toFixed(3));
}

const samplePrompt = 'Could you please maybe summarize the following support ticket {{ticket}} briefly and concisely while also providing comprehensive detail?';

// Prompt Doctor
const pdLats = [];
for (let i = 0; i < 200; i++) {
  const t0 = performance.now();
  analyzePromptBrowser(samplePrompt, 'summarization');
  pdLats.push(performance.now() - t0);
}

// Evaluation scaling
const evalScaling = [];
for (const n of [10, 50, 100, 500, 1000]) {
  const t0 = performance.now();
  for (let i = 0; i < n; i++) {
    evaluateSingleCaseBrowser(
      JSON.stringify({ service: 'svc-' + i, severity: 'high', latency_ms: 200 + i }),
      JSON.stringify({ service: 'svc-' + i, severity: 'high', latency_ms: 200 + i }),
      'Service svc-' + i + ' reported high latency.',
      { evaluators: ['json_valid', 'required_fields', 'semantic_similarity', 'context_grounding'], required_fields: ['service', 'severity', 'latency_ms'] }
    );
  }
  const ms = performance.now() - t0;
  evalScaling.push({
    case_count: n,
    total_ms: Number(ms.toFixed(2)),
    ms_per_case: Number((ms / n).toFixed(4)),
    throughput_cases_per_sec: Number((n / Math.max(ms / 1000, 1e-6)).toFixed(1)),
  });
}

// Router
const rLats = [];
for (let i = 0; i < 200; i++) {
  const t0 = performance.now();
  simulateRoutingBrowser('Classify enterprise ticket #' + i + ' about billing', { strategy: 'balanced' });
  rLats.push(performance.now() - t0);
}

// Optimizer
const opt0 = performance.now();
const opt = optimizePromptBrowser('Classify this email {{email}} maybe.', { task_type: 'classification', mode: 'balanced', algorithm: 'beam', max_iterations: 3 });
const optMs = performance.now() - opt0;

console.log(JSON.stringify({
  generated_at: new Date().toISOString(),
  execution_mode: 'typescript_standalone_engine_node_v8',
  prompt_doctor: {
    iterations: 200,
    p50_ms: pct(pdLats, 50),
    p95_ms: pct(pdLats, 95),
    throughput_ops_per_sec: Number((200 / (pdLats.reduce((a, b) => a + b, 0) / 1000)).toFixed(1)),
  },
  evaluation_scaling: evalScaling,
  router: { p50_ms: pct(rLats, 50), p95_ms: pct(rLats, 95) },
  optimizer_beam: {
    elapsed_ms: Number(optMs.toFixed(2)),
    candidates_evaluated: opt.candidates.length,
    baseline_obj: opt.baseline.objective_score,
    winner_obj: opt.winner.objective_score,
    pareto_count: opt.pareto_candidate_ids.length,
  },
}, null, 2));
`;

const tmpEntry = path.join(root, '.tmp_bench_entry.ts');
fs.writeFileSync(tmpEntry, entryCode, 'utf8');
try {
  const esbuild = path.join(root, 'frontend', 'node_modules', '.bin', 'esbuild');
  execSync(`"${esbuild}" "${tmpEntry}" --bundle --platform=node --format=esm --outfile="${tmpOut}"`, { stdio: 'inherit' });
  const raw = execSync(`node "${tmpOut}"`, { encoding: 'utf8' });
  const parsed = JSON.parse(raw);
  parsed.environment = { platform: os.platform(), arch: os.arch(), node: process.version };
  const outJson = path.join(root, 'benchmarks', 'results', 'browser_latest.json');
  fs.writeFileSync(outJson, JSON.stringify(parsed, null, 2), 'utf8');
  console.log(JSON.stringify(parsed, null, 2));
} finally {
  if (fs.existsSync(tmpEntry)) fs.unlinkSync(tmpEntry);
  if (fs.existsSync(tmpOut)) fs.unlinkSync(tmpOut);
}
