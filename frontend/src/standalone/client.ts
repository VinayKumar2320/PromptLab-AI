/**
 * Standalone browser-side API dispatcher.
 * Serves all PromptLab AI core workflows locally with ZERO backend calls required.
 */
import demoData from './demoData.json';
import { analyzePromptBrowser, estimateTokens } from './promptDoctor';
import { aggregateStatisticsBrowser, evaluateSingleCaseBrowser, tfidfCosineSimilarity } from './evaluators';
import { DatasetCaseLike, optimizePromptBrowser } from './optimizer';
import { executeRoutingBrowser, simulateRoutingBrowser } from './router';
import { runReliabilitySuiteBrowser } from './reliability';
import { kvGet, kvSet } from './storage';

function newId(prefix = 'id'): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

interface StoredTrace {
  id: string;
  trace_id: string;
  endpoint: string;
  method: string;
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

interface StoredDataset {
  id: string;
  name: string;
  slug: string;
  description: string;
  task_category: string;
  version: string;
  provenance: string;
  license: string;
  is_builtin: boolean;
  case_count: number;
  tags: string[];
  created_at: string;
  cases: DatasetCaseLike[];
}

interface StoredPrompt {
  id: string;
  name: string;
  task_type: string;
  description: string;
  tags: string[];
  is_builtin: boolean;
  production_version_id: string | null;
  versions: {
    id: string;
    version_number: number;
    content: string;
    system_prompt: string;
    variables: string[];
    change_note: string;
    tags: string[];
    quality_score: number;
    is_production: boolean;
    created_at: string;
  }[];
}

interface StoredExperiment {
  id: string;
  name: string;
  status: string;
  execution_mode: string;
  is_builtin: boolean;
  progress_completed: number;
  progress_total: number;
  total_tokens: number;
  total_cost_usd: number;
  created_at: string;
  summary: {
    overall: Record<string, number>;
    by_model: Record<string, unknown>[];
  };
  runs: Record<string, unknown>[];
}

function extractVars(template: string): string[] {
  const seen = new Set<string>();
  const re = /\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(template))) {
    seen.add(m[1]);
  }
  return [...seen];
}

function renderSafe(template: string, variables: Record<string, unknown>) {
  const req = extractVars(template);
  const missing = req.filter((v) => !(v in variables));
  const rendered = template.replace(/\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}/g, (match, key) =>
    key in variables ? String(variables[key]) : match
  );
  return { required_variables: req, missing_variables: missing, valid: missing.length === 0, rendered };
}

async function recordTrace(endpoint: string, modelId: string, durationMs: number, extra: Partial<StoredTrace> = {}) {
  const traces = await kvGet<StoredTrace[]>('traces', []);
  const t: StoredTrace = {
    id: newId('tr'),
    trace_id: newId('browser').replace(/-/g, '').slice(0, 24),
    endpoint,
    method: 'POST',
    provider: 'browser_standalone',
    model_id: modelId,
    status_code: 200,
    duration_ms: Number(durationMs.toFixed(2)),
    input_tokens: extra.input_tokens ?? 0,
    output_tokens: extra.output_tokens ?? 0,
    cost_usd: 0,
    cache_hit: extra.cache_hit ?? false,
    content_logged: false,
    routing_summary: extra.routing_summary ?? null,
    spans: extra.spans ?? [
      { span_id: newId('sp'), name: 'browser_validation', duration_ms: 0.2, status: 'ok' },
      { span_id: newId('sp'), name: 'local_compute', duration_ms: Number(Math.max(0.1, durationMs - 0.2).toFixed(2)), status: 'ok' },
    ],
    created_at: new Date().toISOString(),
  };
  await kvSet('traces', [t, ...traces].slice(0, 80));
  return t;
}

async function getAllDatasets(): Promise<StoredDataset[]> {
  const custom = await kvGet<StoredDataset[]>('datasets', []);
  return [...(demoData.datasets as StoredDataset[]), ...custom];
}

async function getAllPrompts(): Promise<StoredPrompt[]> {
  const custom = await kvGet<StoredPrompt[]>('prompts', []);
  return [...custom, demoData.starter_prompt as StoredPrompt];
}

async function getAllExperiments(): Promise<StoredExperiment[]> {
  const custom = await kvGet<StoredExperiment[]>('experiments', []);
  return [...custom, demoData.baseline_experiment as StoredExperiment];
}

function parseCsvSimple(text: string): Record<string, string>[] {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2) return [];
  const headers = lines[0].split(',').map((h) => h.trim().replace(/^"|"$/g, ''));
  return lines.slice(1).filter(Boolean).map((line) => {
    const vals = line.split(',').map((v) => v.trim().replace(/^"|"$/g, ''));
    const row: Record<string, string> = {};
    headers.forEach((h, i) => {
      row[h] = vals[i] ?? '';
    });
    return row;
  });
}

export async function dispatchStandalone<T>(path: string, options: RequestInit = {}): Promise<T> {
  const t0 = performance.now();
  const method = (options.method || 'GET').toUpperCase();
  const [cleanPath, queryStr] = path.split('?');
  const params = new URLSearchParams(queryStr || '');
  const bodyObj =
    options.body && typeof options.body === 'string'
      ? (JSON.parse(options.body) as Record<string, unknown>)
      : {};

  // Health / Settings / Providers / Models
  if (cleanPath === '/api/v1/health') {
    return {
      status: 'ok',
      service: 'PromptLab AI (Standalone Browser Runtime)',
      version: '1.3.0',
      runtime: 'browser_standalone',
      timestamp: new Date().toISOString(),
    } as T;
  }

  if (cleanPath === '/api/v1/runtime/status') {
    return {
      status: 'ok',
      version: '1.1.0',
      public_demo_mode: true,
      ollama_enabled: false,
      custom_endpoints_enabled: false,
      content_logging_enabled: false,
      supported_modes: ['instant_demo'],
      cold_start_note: 'Running standalone in browser (zero backend cold starts).',
    } as T;
  }

  if (cleanPath === '/api/v1/evaluations/semantic' && method === 'POST') {
    const sim = tfidfCosineSimilarity(String(bodyObj.text_a || ''), String(bodyObj.text_b || ''));
    return {
      similarity: Number(sim.toFixed(4)),
      embedding_backend: 'tfidf_browser_fallback',
      is_dense_embedding: false,
      dimensions: null,
      passed: sim >= 0.45,
      explanation: 'Zero-download browser TF-IDF cosine similarity. Connect optional FastAPI backend with Ollama nomic-embed-text or a provider key for dense embeddings.',
    } as T;
  }

  if (cleanPath === '/api/v1/evaluations/judge' && method === 'POST') {
    throw new Error('Live LLM-as-judge requires the optional FastAPI backend with a configured provider API key or local Ollama.');
  }

  if (cleanPath === '/api/v1/prompts/optimize/live' && method === 'POST') {
    throw new Error('Live LLM-based prompt optimization requires the optional FastAPI backend with a provider API key or local Ollama.');
  }

  if (cleanPath === '/api/v1/settings' && method === 'GET') {
    const mode = await kvGet<string>('exec_mode', 'instant_demo');
    return {
      session_id: 'browser-local',
      execution_mode: mode,
      default_provider: 'demo',
      default_model: 'recorded-balanced-demo',
      fallback_model: 'recorded-fast-demo',
      max_concurrency: 2,
      request_timeout_seconds: 30,
      max_tokens: 1024,
      budget_limit_usd: 5,
      budget_spent_usd: 0,
      log_content: false,
      enable_semantic_cache: false,
      configured_keys: [],
      apple_silicon_profile: {
        recommended_models: ['llama3.2:3b (4GB RAM)', 'qwen2.5:7b (8GB RAM)', 'mistral:7b (8GB RAM)'],
        ollama_keep_alive: '5m',
        ollama_max_concurrency: 2,
        note: 'Connect local FastAPI backend (make dev) to run Ollama inference on your MacBook.',
      },
      allow_local_ollama: false,
    } as T;
  }

  if (cleanPath === '/api/v1/settings' && method === 'PUT') {
    const mode = String(bodyObj.execution_mode || 'instant_demo');
    await kvSet('exec_mode', mode);
    return { status: 'updated', execution_mode: mode } as T;
  }

  if (cleanPath === '/api/v1/providers') {
    return { providers: demoData.providers, execution_mode: 'instant_demo' } as T;
  }

  if (cleanPath === '/api/v1/models') {
    return { models: demoData.models, count: demoData.models.length } as T;
  }

  if (cleanPath === '/api/v1/settings/credentials') {
    throw new Error('Provider API keys are only accepted when connected to the optional FastAPI backend (for security, keys are not stored in browser storage).');
  }

  // Prompt Doctor
  if (cleanPath === '/api/v1/prompts/analyze' && method === 'POST') {
    const res = analyzePromptBrowser(String(bodyObj.prompt || ''), String(bodyObj.task_type || 'general'));
    const count = await kvGet<number>('prompts_analyzed_count', 0);
    await kvSet('prompts_analyzed_count', count + 1);
    const tr = await recordTrace(cleanPath, 'prompt-doctor-browser', performance.now() - t0, { input_tokens: res.token_estimate });
    return { ...res, trace_id: tr.trace_id } as T;
  }

  // Optimizer
  if (cleanPath === '/api/v1/prompts/optimize' && method === 'POST') {
    let cases: DatasetCaseLike[] = [];
    if (bodyObj.dataset_id) {
      const ds = (await getAllDatasets()).find((d) => d.id === bodyObj.dataset_id);
      cases = ds?.cases || [];
    }
    const res = optimizePromptBrowser(String(bodyObj.prompt || ''), {
      task_type: String(bodyObj.task_type || 'general'),
      mode: String(bodyObj.mode || 'balanced'),
      algorithm: String(bodyObj.algorithm || 'beam'),
      max_iterations: Number(bodyObj.max_iterations || 3),
      cases,
    });
    await recordTrace(cleanPath, `optimizer-${res.algorithm}-browser`, performance.now() - t0);
    return res as T;
  }

  // Safe template render
  if (cleanPath === '/api/v1/prompts/render' && method === 'POST') {
    return renderSafe(String(bodyObj.template || ''), (bodyObj.variables as Record<string, unknown>) || {}) as T;
  }

  // Prompt Registry
  if (cleanPath === '/api/v1/prompts' && method === 'GET') {
    const prompts = await getAllPrompts();
    return {
      prompts: prompts.map((p) => ({
        id: p.id,
        name: p.name,
        task_type: p.task_type,
        description: p.description,
        tags: p.tags,
        is_builtin: p.is_builtin,
        version_count: p.versions.length,
        production_version_id: p.production_version_id,
        latest_quality_score: p.versions[0]?.quality_score ?? null,
        latest_version_number: p.versions[0]?.version_number ?? 0,
      })),
      count: prompts.length,
    } as T;
  }

  if (cleanPath === '/api/v1/prompts' && method === 'POST') {
    const custom = await kvGet<StoredPrompt[]>('prompts', []);
    const content = String(bodyObj.content || '');
    const taskType = String(bodyObj.task_type || 'general');
    const score = analyzePromptBrowser(content, taskType).overall_score;
    const pid = newId('pr');
    const vid = newId('pv');
    const artifact: StoredPrompt = {
      id: pid,
      name: String(bodyObj.name || 'Untitled Prompt'),
      task_type: taskType,
      description: String(bodyObj.description || ''),
      tags: [],
      is_builtin: false,
      production_version_id: null,
      versions: [
        {
          id: vid,
          version_number: 1,
          content,
          system_prompt: String(bodyObj.system_prompt || ''),
          variables: extractVars(content),
          change_note: String(bodyObj.change_note || 'Initial browser version'),
          tags: [],
          quality_score: score,
          is_production: false,
          created_at: new Date().toISOString(),
        },
      ],
    };
    await kvSet('prompts', [artifact, ...custom]);
    return { id: pid, name: artifact.name, version_id: vid, version_number: 1, quality_score: score } as T;
  }

  const verMatch = cleanPath.match(/^\/api\/v1\/prompts\/([^/]+)\/versions$/);
  if (verMatch && method === 'GET') {
    const p = (await getAllPrompts()).find((x) => x.id === verMatch[1]);
    if (!p) throw new Error('Prompt not found.');
    return { prompt: p, versions: p.versions } as T;
  }

  // Playground
  if (cleanPath === '/api/v1/playground/compare' && method === 'POST') {
    const targets = (bodyObj.targets as { provider: string; model: string }[]) || [];
    const prompt = String(bodyObj.prompt || '');
    const inTok = estimateTokens(prompt);
    const results = targets.map((t) => {
      if (t.provider !== 'demo') {
        return {
          provider: t.provider,
          model: t.model,
          output: '',
          status: 'error',
          input_tokens: 0,
          output_tokens: 0,
          total_tokens: 0,
          ttft_ms: null,
          latency_ms: 0,
          estimated_cost_usd: 0,
          retry_count: 0,
          error_message: `Live provider '${t.provider}' requires the optional FastAPI backend (not available on static GitHub Pages). Select a 'demo' profile or configure a backend URL in Settings.`,
          metric_provenance: { response: 'backend_required' },
        };
      }
      const out = prompt.toLowerCase().includes('json')
        ? JSON.stringify({ mode: 'browser_standalone_preview', model_profile: t.model, estimated_input_tokens: inTok, note: 'Deterministic preview — NOT live LLM inference.' }, null, 2)
        : `[BROWSER DEMO PREVIEW — ${t.model}]\nDeterministic offline preview (NOT live LLM inference).\n- Estimated prompt tokens: ${inTok}\n- Connect optional FastAPI backend for live Gemini/OpenAI/Anthropic/Ollama calls.`;
      const outTok = estimateTokens(out);
      return {
        provider: 'demo',
        model: t.model,
        output: out,
        status: 'completed',
        input_tokens: inTok,
        output_tokens: outTok,
        total_tokens: inTok + outTok,
        ttft_ms: 1.5,
        latency_ms: Number((performance.now() - t0 + 1.2).toFixed(2)),
        estimated_cost_usd: 0,
        retry_count: 0,
        error_message: null,
        metric_provenance: { response: 'browser_demo_preview', tokens: 'estimated', cost: 'zero_demo_mode' },
      };
    });
    await recordTrace(cleanPath, 'playground-browser', performance.now() - t0, { input_tokens: inTok });
    return { results, total_cost_usd: 0 } as T;
  }

  // Datasets
  if (cleanPath === '/api/v1/datasets' && method === 'GET') {
    const all = await getAllDatasets();
    return {
      datasets: all.map(({ cases: _c, ...meta }) => meta),
      count: all.length,
    } as T;
  }

  if (cleanPath === '/api/v1/datasets' && method === 'POST') {
    const custom = await kvGet<StoredDataset[]>('datasets', []);
    const cases = (bodyObj.cases as DatasetCaseLike[]) || [];
    const ds: StoredDataset = {
      id: newId('ds'),
      name: String(bodyObj.name || 'Custom Dataset'),
      slug: String(bodyObj.name || 'custom').toLowerCase().replace(/[^a-z0-9]+/g, '-'),
      description: String(bodyObj.description || 'Browser-stored dataset (IndexedDB)'),
      task_category: String(bodyObj.task_category || 'general'),
      version: '1.0.0',
      provenance: 'User-created in browser (IndexedDB)',
      license: 'Custom',
      is_builtin: false,
      case_count: cases.length,
      tags: ['local'],
      created_at: new Date().toISOString(),
      cases,
    };
    await kvSet('datasets', [ds, ...custom]);
    return { id: ds.id, name: ds.name, case_count: ds.case_count } as T;
  }

  if (cleanPath === '/api/v1/datasets/import' && method === 'POST' && options.body instanceof FormData) {
    const file = options.body.get('file') as File | null;
    if (!file) throw new Error('No file selected.');
    if (file.size > 5 * 1024 * 1024) throw new Error('File exceeds 5 MB browser import limit.');
    const text = await file.text();
    const fname = file.name.toLowerCase();
    let rows: Record<string, unknown>[] = [];
    if (fname.endsWith('.json')) {
      const parsed = JSON.parse(text);
      rows = Array.isArray(parsed) ? parsed : parsed.cases || [];
    } else if (fname.endsWith('.jsonl')) {
      rows = text.split('\n').filter((l) => l.trim()).map((l) => JSON.parse(l));
    } else if (fname.endsWith('.csv')) {
      rows = parseCsvSimple(text);
    } else {
      throw new Error('Only .csv, .json, and .jsonl files are supported.');
    }
    const cases: DatasetCaseLike[] = rows.slice(0, 1000).map((r, i) => ({
      external_id: String(r.external_id || r.id || `IMP-${i + 1}`),
      split: i % 4 === 0 ? 'test' : 'dev',
      input_variables: (r.input_variables as Record<string, unknown>) || r,
      expected_output: String(r.expected_output || r.expected || ''),
      reference_context: String(r.reference_context || ''),
      evaluation_criteria: (r.evaluation_criteria as Record<string, unknown>) || {},
    }));
    const custom = await kvGet<StoredDataset[]>('datasets', []);
    const ds: StoredDataset = {
      id: newId('ds'),
      name: params.get('name') || file.name,
      slug: file.name.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
      description: `Imported locally from ${file.name}`,
      task_category: params.get('task_category') || 'general',
      version: '1.0.0',
      provenance: `Local upload: ${file.name}`,
      license: 'User-provided',
      is_builtin: false,
      case_count: cases.length,
      tags: ['imported'],
      created_at: new Date().toISOString(),
      cases,
    };
    await kvSet('datasets', [ds, ...custom]);
    return { id: ds.id, name: ds.name, case_count: ds.case_count } as T;
  }

  const dsSynMatch = cleanPath.match(/^\/api\/v1\/datasets\/([^/]+)\/synthetic$/);
  if (dsSynMatch && method === 'POST') {
    const custom = await kvGet<StoredDataset[]>('datasets', []);
    const idx = custom.findIndex((d) => d.id === dsSynMatch[1]);
    if (idx === -1) throw new Error('Dataset not found or read-only built-in.');
    const count = Math.min(25, Math.max(1, Number(bodyObj.count || 5)));
    for (let i = 0; i < count; i++) {
      custom[idx].cases.push({
        external_id: `SYN-${custom[idx].cases.length + 1}`,
        split: i % 3 === 0 ? 'test' : 'dev',
        input_variables: { text: `Synthetic test input #${i + 1}` },
        expected_output: i % 2 === 0 ? 'positive' : 'negative',
      });
    }
    custom[idx].case_count = custom[idx].cases.length;
    await kvSet('datasets', custom);
    return { dataset_id: custom[idx].id, added: count, case_count: custom[idx].case_count } as T;
  }

  const dsDetailMatch = cleanPath.match(/^\/api\/v1\/datasets\/([^/]+)$/);
  if (dsDetailMatch && method === 'GET') {
    const ds = (await getAllDatasets()).find((d) => d.id === dsDetailMatch[1]);
    if (!ds) throw new Error('Dataset not found.');
    const { cases, ...meta } = ds;
    return {
      dataset: meta,
      cases: cases.map((c, idx) => ({
        id: `${ds.id}-${idx}`,
        external_id: c.external_id,
        input_variables: c.input_variables || {},
        expected_output: c.expected_output || '',
        reference_context: c.reference_context || '',
        difficulty: 'medium',
        split: c.split || 'dev',
        evaluation_criteria: c.evaluation_criteria || {},
        tags: [],
        has_recorded_responses: Boolean(c.recorded_responses && Object.keys(c.recorded_responses).length),
      })),
    } as T;
  }

  // Evaluations
  if (cleanPath === '/api/v1/evaluations' && method === 'POST') {
    const rawCases = (bodyObj.cases as { id?: string; output?: string; expected_output?: string; reference_context?: string; criteria?: Record<string, unknown> }[]) || [];
    const evaluators = bodyObj.evaluators as string[] | undefined;
    const caseResults = rawCases.map((c) => {
      const crit = { ...(c.criteria || {}) };
      if (evaluators?.length) crit.evaluators = evaluators;
      const ev = evaluateSingleCaseBrowser(c.output || '', c.expected_output || '', c.reference_context || '', crit);
      return { id: c.id || 'case-1', output: c.output || '', expected_output: c.expected_output || '', ...ev };
    });
    const stats = aggregateStatisticsBrowser(caseResults.map((r) => r.score), caseResults.map((r) => r.passed));
    const rec = {
      id: newId('ev'),
      name: String(bodyObj.name || 'Browser Evaluation'),
      overall_score: stats.mean,
      pass_rate: stats.pass_rate,
      statistics: stats,
      results: caseResults,
      execution_mode: 'deterministic_browser',
      created_at: new Date().toISOString(),
    };
    const all = await kvGet<typeof rec[]>('evaluations', []);
    await kvSet('evaluations', [rec, ...all].slice(0, 40));
    await recordTrace(cleanPath, 'eval-engine-browser', performance.now() - t0);
    return rec as T;
  }

  // Experiments
  if (cleanPath === '/api/v1/experiments' && method === 'GET') {
    const all = await getAllExperiments();
    return {
      experiments: all.map((e) => ({
        id: e.id,
        name: e.name,
        status: e.status,
        execution_mode: e.execution_mode,
        is_builtin: e.is_builtin,
        progress_completed: e.progress_completed,
        progress_total: e.progress_total,
        total_tokens: e.total_tokens,
        total_cost_usd: e.total_cost_usd,
        overall_score: e.summary?.overall?.mean ?? 0,
        pass_rate: e.summary?.overall?.pass_rate ?? 0,
        created_at: e.created_at,
      })),
    } as T;
  }

  if (cleanPath === '/api/v1/experiments' && method === 'POST') {
    const datasetIds = (bodyObj.dataset_ids as string[]) || [];
    const allDs = await getAllDatasets();
    const chosen = allDs.filter((d) => datasetIds.includes(d.id));
    const runs: Record<string, unknown>[] = [];
    const scores: number[] = [];
    const flags: boolean[] = [];
    const lats: number[] = [];
    const byModelMap = new Map<string, { score: number; passed: boolean; lat: number; tok: number }[]>();

    for (const ds of chosen) {
      for (const tc of ds.cases) {
        for (const [mid, rawRec] of Object.entries(tc.recorded_responses || {})) {
          const out = typeof rawRec === 'string' ? rawRec : String(rawRec.output || '');
          const lat = typeof rawRec === 'object' && rawRec && 'latency_ms' in rawRec ? Number((rawRec as Record<string, unknown>).latency_ms) : 250;
          const ev = evaluateSingleCaseBrowser(out, tc.expected_output || '', tc.reference_context || '', tc.evaluation_criteria || {});
          const mk = `demo/${mid}`;
          if (!byModelMap.has(mk)) byModelMap.set(mk, []);
          byModelMap.get(mk)!.push({ score: ev.score, passed: ev.passed, lat, tok: estimateTokens(out) + 40 });
          scores.push(ev.score);
          flags.push(ev.passed);
          lats.push(lat);
          runs.push({
            id: newId('run'),
            prompt_label: 'demo-prompt',
            provider: 'demo',
            model_id: mid,
            test_case_id: tc.external_id,
            score: ev.score,
            passed: ev.passed,
            status: 'completed',
            latency_ms: lat,
            input_tokens: 40,
            output_tokens: estimateTokens(out),
            cost_usd: 0,
            metric_provenance: 'recorded_benchmark',
            output_preview: out.slice(0, 180),
          });
        }
      }
    }

    const byModel = [...byModelMap.entries()].map(([key, grp]) => {
      const st = aggregateStatisticsBrowser(grp.map((g) => g.score), grp.map((g) => g.passed), grp.map((g) => g.lat));
      return {
        key,
        avg_score: st.mean,
        pass_rate: st.pass_rate,
        p50_latency_ms: st.p50_latency_ms,
        p95_latency_ms: st.p95_latency_ms,
        cost_per_request_usd: 0,
        total_tokens: grp.reduce((a, g) => a + g.tok, 0),
        error_rate: 0,
        pareto_cost: true,
      };
    });

    const exp: StoredExperiment = {
      id: newId('exp'),
      name: String(bodyObj.name || 'Browser Benchmark Run'),
      status: 'completed',
      execution_mode: 'recorded_demo_browser',
      is_builtin: false,
      progress_completed: runs.length,
      progress_total: runs.length,
      total_tokens: byModel.reduce((a, m) => a + m.total_tokens, 0),
      total_cost_usd: 0,
      created_at: new Date().toISOString(),
      summary: {
        overall: aggregateStatisticsBrowser(scores, flags, lats),
        by_model: byModel,
      },
      runs,
    };
    const custom = await kvGet<StoredExperiment[]>('experiments', []);
    await kvSet('experiments', [exp, ...custom]);
    await recordTrace(cleanPath, 'benchmark-browser', performance.now() - t0);
    return exp as T;
  }

  const expMatch = cleanPath.match(/^\/api\/v1\/experiments\/([^/]+)$/);
  if (expMatch && method === 'GET') {
    const exp = (await getAllExperiments()).find((e) => e.id === expMatch[1]);
    if (!exp) throw new Error('Experiment not found.');
    return exp as T;
  }

  // Model Router
  if (cleanPath === '/api/v1/router/simulate' && method === 'POST') {
    const decision = simulateRoutingBrowser(String(bodyObj.prompt || ''), {
      strategy: String(bodyObj.strategy || 'balanced'),
      require_json_schema: Boolean(bodyObj.require_json_schema),
      prefer_local: Boolean(bodyObj.prefer_local),
      privacy_strict: Boolean(bodyObj.privacy_strict),
      max_latency_ms: bodyObj.max_latency_ms ? Number(bodyObj.max_latency_ms) : null,
    });
    await recordTrace(cleanPath, decision.selected_model, performance.now() - t0, { routing_summary: decision.rationale });
    return decision as T;
  }

  if (cleanPath === '/api/v1/router/execute' && method === 'POST') {
    const res = executeRoutingBrowser(String(bodyObj.prompt || ''), {
      strategy: String(bodyObj.strategy || 'balanced'),
      require_json_schema: Boolean(bodyObj.require_json_schema),
      prefer_local: Boolean(bodyObj.prefer_local),
      privacy_strict: Boolean(bodyObj.privacy_strict),
    });
    await recordTrace(cleanPath, res.decision.selected_model, performance.now() - t0, {
      cache_hit: res.cache_hit,
      routing_summary: res.decision.rationale,
    });
    return res as T;
  }

  // Reliability Lab
  if (cleanPath === '/api/v1/reliability/run' && method === 'POST') {
    const rep = runReliabilitySuiteBrowser(
      String(bodyObj.prompt || ''),
      String(bodyObj.system_prompt || ''),
      bodyObj.sample_output ? String(bodyObj.sample_output) : null
    );
    await recordTrace(cleanPath, 'agentguard-browser', performance.now() - t0);
    return rep as T;
  }

  // Regression gate
  if (cleanPath === '/api/v1/regression/run' && method === 'POST') {
    const base = (bodyObj.baseline_metrics as Record<string, number>) || {};
    const cand = (bodyObj.candidate_metrics as Record<string, number>) || {};
    const th = (bodyObj.thresholds as Record<string, number>) || {};
    const checks: { metric: string; actual: number; threshold: string; passed: boolean }[] = [];
    if ('min_accuracy' in th) checks.push({ metric: 'accuracy', actual: Number(cand.accuracy ?? 0), threshold: `>= ${th.min_accuracy}`, passed: Number(cand.accuracy ?? 0) >= th.min_accuracy });
    if ('min_pass_rate' in th) checks.push({ metric: 'pass_rate', actual: Number(cand.pass_rate ?? 0), threshold: `>= ${th.min_pass_rate}`, passed: Number(cand.pass_rate ?? 0) >= th.min_pass_rate });
    if ('max_p95_latency_ms' in th) checks.push({ metric: 'p95_latency_ms', actual: Number(cand.p95_latency_ms ?? 0), threshold: `<= ${th.max_p95_latency_ms}ms`, passed: Number(cand.p95_latency_ms ?? 0) <= th.max_p95_latency_ms });
    if ('max_token_increase_pct' in th && base.total_tokens) {
      const pct = Number((((cand.total_tokens ?? base.total_tokens) - base.total_tokens) / base.total_tokens * 100).toFixed(2));
      checks.push({ metric: 'token_increase_pct', actual: pct, threshold: `<= +${th.max_token_increase_pct}%`, passed: pct <= th.max_token_increase_pct });
    }
    const passed = checks.every((c) => c.passed);
    return { passed, status: passed ? 'PASS' : 'FAIL', checks, baseline_metrics: base, candidate_metrics: cand } as T;
  }

  // Observability
  if (cleanPath === '/api/v1/observability/traces') {
    const traces = await kvGet<StoredTrace[]>('traces', []);
    return { traces } as T;
  }

  // Analytics Summary
  if (cleanPath === '/api/v1/analytics/summary') {
    const promptsAnalyzed = await kvGet<number>('prompts_analyzed_count', 0);
    const evals = await kvGet<{ overall_score: number }[]>('evaluations', []);
    const ds = await getAllDatasets();
    const exps = await getAllExperiments();
    const traces = await kvGet<StoredTrace[]>('traces', []);
    const avgEval = evals.length
      ? evals.reduce((a, e) => a + e.overall_score, 0) / evals.length
      : (exps[0]?.summary?.overall?.mean ?? null);
    const modelMap = new Map<string, number>();
    traces.forEach((t) => modelMap.set(t.model_id, (modelMap.get(t.model_id) || 0) + 1));

    return {
      prompts_analyzed: promptsAnalyzed,
      evaluation_runs: evals.length,
      experiments_count: exps.length,
      datasets_count: ds.length,
      available_models: demoData.models.length,
      avg_evaluation_score: avgEval,
      token_consumption: exps.reduce((a, e) => a + e.total_tokens, 0) + traces.reduce((a, t) => a + t.input_tokens + t.output_tokens, 0),
      estimated_cost_usd: exps.reduce((a, e) => a + e.total_cost_usd, 0),
      request_volume: traces.length,
      error_rate: 0,
      cache_hit_rate: traces.length ? traces.filter((t) => t.cache_hit).length / traces.length : 0,
      model_usage: [...modelMap.entries()].map(([model, count]) => ({ model, count })),
      recent_experiments: exps.slice(0, 5).map((e) => ({
        id: e.id,
        name: e.name,
        status: e.status,
        execution_mode: e.execution_mode,
        is_builtin: e.is_builtin,
        overall_score: e.summary?.overall?.mean ?? 0,
        pass_rate: e.summary?.overall?.pass_rate ?? 0,
        created_at: e.created_at,
      })),
      execution_mode: 'browser_standalone',
      privacy: { content_logging_enabled: false },
    } as T;
  }

  throw new Error(`Endpoint '${cleanPath}' is not available in browser standalone mode.`);
}

export async function exportStandaloneBlob(path: string): Promise<Blob> {
  const [cleanPath, queryStr] = path.split('?');
  const params = new URLSearchParams(queryStr || '');
  const fmt = params.get('format') || 'json';

  const dsMatch = cleanPath.match(/^\/api\/v1\/datasets\/([^/]+)\/export$/);
  if (dsMatch) {
    const ds = (await getAllDatasets()).find((d) => d.id === dsMatch[1]);
    if (!ds) throw new Error('Dataset not found.');
    if (fmt === 'csv') {
      const header = 'external_id,split,expected_output,reference_context\n';
      const rows = ds.cases.map((c) => `"${c.external_id}","${c.split || 'dev'}","${(c.expected_output || '').replace(/"/g, '""')}","${(c.reference_context || '').replace(/"/g, '""')}"`).join('\n');
      return new Blob([header + rows], { type: 'text/csv' });
    }
    return new Blob([JSON.stringify(ds, null, 2)], { type: 'application/json' });
  }

  const expMatch = cleanPath.match(/^\/api\/v1\/experiments\/([^/]+)\/export$/);
  if (expMatch) {
    const exp = (await getAllExperiments()).find((e) => e.id === expMatch[1]);
    if (!exp) throw new Error('Experiment not found.');
    if (fmt === 'csv') {
      const header = 'model_id,test_case_id,score,passed,latency_ms,provenance\n';
      const rows = exp.runs.map((r) => `"${r.model_id}","${r.test_case_id}",${r.score},${r.passed},${r.latency_ms},"${r.metric_provenance}"`).join('\n');
      return new Blob([header + rows], { type: 'text/csv' });
    }
    if (fmt === 'html') {
      const esc = (s: unknown) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      const rowsHtml = exp.runs.map((r) => `<tr><td>${esc(r.model_id)}</td><td>${esc(r.test_case_id)}</td><td>${Number(r.score).toFixed(3)}</td><td>${r.passed ? 'PASS' : 'FAIL'}</td><td>${r.latency_ms}ms</td></tr>`).join('');
      const html = `<!doctype html><html><head><meta charset="utf-8"><title>${esc(exp.name)}</title><style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem}table{width:100%;border-collapse:collapse}th,td{border-bottom:1px solid #ddd;padding:.5rem;text-align:left}</style></head><body><h1>${esc(exp.name)}</h1><p>Mode: <strong>${esc(exp.execution_mode)}</strong></p><table><thead><tr><th>Model</th><th>Case</th><th>Score</th><th>Status</th><th>Latency</th></tr></thead><tbody>${rowsHtml}</tbody></table></body></html>`;
      return new Blob([html], { type: 'text/html' });
    }
    return new Blob([JSON.stringify(exp, null, 2)], { type: 'application/json' });
  }

  throw new Error('Export endpoint unavailable.');
}
