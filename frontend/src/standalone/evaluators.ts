/**
 * Browser-side Evaluation Engine (parity port of backend/app/evaluators/engine.py).
 */
export interface SingleEvalItem {
  evaluator: string;
  kind: 'deterministic' | 'semantic_tfidf' | 'llm_judge_proxy';
  score: number;
  passed: boolean;
  explanation: string;
}

export interface CaseEvalResult {
  score: number;
  passed: boolean;
  threshold: number;
  evaluator_results: SingleEvalItem[];
}

function tokenize(text: string): string[] {
  return (text || '').toLowerCase().match(/[a-z0-9]+/g) || [];
}

export function tfidfCosineSimilarity(a: string, b: string): number {
  const toksA = tokenize(a);
  const toksB = tokenize(b);
  if (!toksA.length && !toksB.length) return 1.0;
  if (!toksA.length || !toksB.length) return 0.0;

  const feats = (toks: string[]) => {
    const m = new Map<string, number>();
    for (let i = 0; i < toks.length; i++) {
      m.set(toks[i], (m.get(toks[i]) || 0) + 1);
      if (i < toks.length - 1) {
        const bg = `${toks[i]}_${toks[i + 1]}`;
        m.set(bg, (m.get(bg) || 0) + 1);
      }
    }
    return m;
  };

  const fa = feats(toksA);
  const fb = feats(toksB);
  const vocab = new Set([...fa.keys(), ...fb.keys()]);
  let dot = 0;
  let normA = 0;
  let normB = 0;
  for (const term of vocab) {
    const df = (fa.has(term) ? 1 : 0) + (fb.has(term) ? 1 : 0);
    const idf = Math.log(3 / (df + 1)) + 1.0;
    const va = (fa.get(term) || 0) * idf;
    const vb = (fb.get(term) || 0) * idf;
    dot += va * vb;
    normA += va * va;
    normB += vb * vb;
  }
  const denom = Math.sqrt(normA) * Math.sqrt(normB);
  return denom === 0 ? 0 : Math.min(1, Math.max(0, dot / denom));
}

function tryParseJson(output: string): { ok: boolean; parsed: unknown; err?: string } {
  let raw = (output || '').trim();
  if (raw.startsWith('```')) {
    raw = raw.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  }
  try {
    return { ok: true, parsed: JSON.parse(raw) };
  } catch (e) {
    for (const [open, close] of [['{', '}'], ['[', ']']]) {
      const s = raw.indexOf(open);
      const end = raw.lastIndexOf(close);
      if (s !== -1 && end > s) {
        try {
          return { ok: true, parsed: JSON.parse(raw.slice(s, end + 1)) };
        } catch {
          // continue
        }
      }
    }
    return { ok: false, parsed: null, err: e instanceof Error ? e.message : 'Invalid JSON' };
  }
}

function extractLastNumber(text: string): number | null {
  const cleaned = (text || '').replace(/,/g, '');
  const matches = cleaned.match(/-?\d+(?:\.\d+)?/g);
  if (!matches || !matches.length) return null;
  const val = Number(matches[matches.length - 1]);
  return Number.isFinite(val) ? val : null;
}

function validateSimpleSchema(value: unknown, schema: Record<string, unknown>): string | null {
  const expectedType = schema.type as string | undefined;
  if (expectedType === 'object') {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return 'Expected object';
    const obj = value as Record<string, unknown>;
    const req = (schema.required as string[] | undefined) || [];
    for (const key of req) {
      if (!(key in obj)) return `Missing required property '${key}'`;
    }
    const props = (schema.properties as Record<string, Record<string, unknown>> | undefined) || {};
    for (const [k, propSchema] of Object.entries(props)) {
      if (k in obj) {
        const err = validateSimpleSchema(obj[k], propSchema);
        if (err) return `${k}: ${err}`;
      }
    }
  } else if (expectedType === 'string' && typeof value !== 'string') {
    return 'Expected string';
  } else if (expectedType === 'number' && typeof value !== 'number') {
    return 'Expected number';
  } else if (expectedType === 'boolean' && typeof value !== 'boolean') {
    return 'Expected boolean';
  } else if (expectedType === 'array' && !Array.isArray(value)) {
    return 'Expected array';
  }
  const enumVals = schema.enum as unknown[] | undefined;
  if (enumVals && !enumVals.includes(value)) {
    return `Value '${String(value)}' not in enum [${enumVals.join(', ')}]`;
  }
  return null;
}

export function evaluateSingleCaseBrowser(
  output: string,
  expectedOutput = '',
  referenceContext = '',
  criteria: Record<string, unknown> = {},
  weights?: Record<string, number>
): CaseEvalResult {
  let evaluators = (criteria.evaluators as string[] | undefined) || [];
  if (!evaluators.length) {
    evaluators = expectedOutput ? ['case_insensitive_match', 'semantic_similarity'] : ['length_compliance', 'rubric_judge'];
  }

  const results: SingleEvalItem[] = [];
  for (const name of evaluators) {
    if (name === 'exact_match') {
      const ok = (output || '').trim() === (expectedOutput || '').trim();
      results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: ok ? 'Exact match succeeded.' : 'Output did not exactly match expected text.' });
    } else if (name === 'case_insensitive_match') {
      const ok = (output || '').trim().toLowerCase() === (expectedOutput || '').trim().toLowerCase();
      results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: ok ? 'Case-insensitive match succeeded.' : `Expected '${expectedOutput.slice(0, 60)}' (case-insensitive).` });
    } else if (name === 'substring') {
      const needle = String(criteria.substring || expectedOutput || '');
      const ok = (output || '').toLowerCase().includes(needle.trim().toLowerCase());
      results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: ok ? 'Expected substring present.' : `Missing substring '${needle.slice(0, 60)}'.` });
    } else if (name === 'regex') {
      const pat = String(criteria.regex || '');
      try {
        const ok = !pat || new RegExp(pat, 'is').test(output || '');
        results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: ok ? `Matched regex /${pat}/.` : `Did not match /${pat}/.` });
      } catch {
        results.push({ evaluator: name, kind: 'deterministic', score: 0, passed: false, explanation: 'Invalid regex pattern.' });
      }
    } else if (name === 'json_valid') {
      const { ok, err } = tryParseJson(output);
      results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: ok ? 'Valid JSON output.' : `Invalid JSON: ${err}` });
    } else if (name === 'json_schema') {
      const { ok, parsed, err } = tryParseJson(output);
      if (!ok) {
        results.push({ evaluator: name, kind: 'deterministic', score: 0, passed: false, explanation: `Invalid JSON: ${err}` });
      } else if (!criteria.json_schema) {
        results.push({ evaluator: name, kind: 'deterministic', score: 1, passed: true, explanation: 'Valid JSON (no schema provided).' });
      } else {
        const vErr = validateSimpleSchema(parsed, criteria.json_schema as Record<string, unknown>);
        results.push({ evaluator: name, kind: 'deterministic', score: vErr ? 0 : 1, passed: !vErr, explanation: vErr ? `Schema failed: ${vErr}` : 'Output satisfies JSON Schema.' });
      }
    } else if (name === 'required_fields') {
      const fields = (criteria.required_fields as string[] | undefined) || [];
      const { ok, parsed } = tryParseJson(output);
      if (!fields.length) {
        results.push({ evaluator: name, kind: 'deterministic', score: 1, passed: true, explanation: 'No required fields.' });
      } else if (!ok || typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        results.push({ evaluator: name, kind: 'deterministic', score: 0, passed: false, explanation: 'Expected JSON object.' });
      } else {
        const rec = parsed as Record<string, unknown>;
        const missing = fields.filter((f) => !(f in rec) || rec[f] === null || rec[f] === '');
        const score = (fields.length - missing.length) / fields.length;
        results.push({ evaluator: name, kind: 'deterministic', score: Number(score.toFixed(4)), passed: missing.length === 0, explanation: missing.length ? `Missing: ${missing.join(', ')}` : 'All required fields present.' });
      }
    } else if (name === 'numeric_tolerance') {
      const got = extractLastNumber(output);
      const exp = extractLastNumber(expectedOutput);
      const tol = Number(criteria.tolerance ?? 0.01);
      if (got === null || exp === null) {
        results.push({ evaluator: name, kind: 'deterministic', score: 0, passed: false, explanation: 'Missing numeric value.' });
      } else {
        const diff = Math.abs(got - exp);
        const ok = diff <= tol;
        results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: `Extracted ${got} vs expected ${exp} (|diff|=${diff.toFixed(4)}, tol=${tol}).` });
      }
    } else if (name === 'length_compliance') {
      const wc = (output || '').trim() ? (output || '').trim().split(/\s+/).length : 0;
      const minW = Number(criteria.min_words ?? 1);
      const maxW = Number(criteria.max_words ?? 500);
      const ok = wc >= minW && wc <= maxW;
      results.push({ evaluator: name, kind: 'deterministic', score: ok ? 1 : 0, passed: ok, explanation: `Word count ${wc} ${ok ? 'within' : 'outside'} [${minW}, ${maxW}].` });
    } else if (name === 'keywords') {
      const low = (output || '').toLowerCase();
      const inc = (criteria.must_include as string[] | undefined) || [];
      const exc = (criteria.must_exclude as string[] | undefined) || [];
      const total = inc.length + exc.length;
      if (!total) {
        results.push({ evaluator: name, kind: 'deterministic', score: 1, passed: true, explanation: 'No keyword rules.' });
      } else {
        const hits = inc.filter((k) => low.includes(k.toLowerCase())).length;
        const viol = exc.filter((k) => low.includes(k.toLowerCase())).length;
        const passedChecks = hits + (exc.length - viol);
        results.push({ evaluator: name, kind: 'deterministic', score: Number((passedChecks / total).toFixed(4)), passed: passedChecks === total, explanation: passedChecks === total ? 'All keyword rules passed.' : `${hits}/${inc.length} included, ${viol} forbidden found.` });
      }
    } else if (name === 'semantic_similarity') {
      const sim = tfidfCosineSimilarity(output, expectedOutput);
      results.push({ evaluator: name, kind: 'semantic_tfidf', score: Number(sim.toFixed(4)), passed: sim >= 0.45, explanation: `TF-IDF word/bigram cosine similarity = ${sim.toFixed(3)} (browser offline mode).` });
    } else if (name === 'context_grounding') {
      if (!referenceContext.trim()) {
        results.push({ evaluator: name, kind: 'semantic_tfidf', score: 1, passed: true, explanation: 'No reference context supplied.' });
      } else {
        const stops = new Set(['the', 'a', 'an', 'is', 'are', 'was', 'were', 'in', 'on', 'of', 'to', 'and', 'or', 'for', 'with', 'that', 'this']);
        const outToks = new Set(tokenize(output).filter((t) => !stops.has(t)));
        const ctxToks = new Set(tokenize(referenceContext));
        const overlap = outToks.size ? [...outToks].filter((t) => ctxToks.has(t)).length / outToks.size : 0;
        results.push({ evaluator: name, kind: 'semantic_tfidf', score: Number(Math.min(1, overlap).toFixed(4)), passed: overlap >= 0.35, explanation: `Context token overlap = ${(overlap * 100).toFixed(1)}% (offline proxy).` });
      }
    } else if (name === 'rubric_judge') {
      const out = (output || '').trim();
      if (!out) {
        results.push({ evaluator: name, kind: 'llm_judge_proxy', score: 0, passed: false, explanation: 'Empty output failed rubric.' });
      } else {
        const expWords = (expectedOutput || out).split(/\s+/).length;
        const comp = Math.min(1, out.split(/\s+/).length / Math.max(4, Math.min(30, expWords)));
        const coh = /(.{12,})\1{2,}/.test(out) ? 0.3 : 1.0;
        const rel = expectedOutput ? tfidfCosineSimilarity(out, expectedOutput) : 0.75;
        const sc = Number((0.45 * rel + 0.30 * comp + 0.25 * coh).toFixed(4));
        results.push({ evaluator: name, kind: 'llm_judge_proxy', score: sc, passed: sc >= 0.55, explanation: `Heuristic rubric proxy (not live LLM judge): relevance=${rel.toFixed(2)}, completeness=${comp.toFixed(2)}, coherence=${coh.toFixed(2)}.` });
      }
    }
  }

  const wMap = weights || (criteria.weights as Record<string, number> | undefined) || {};
  let sumW = 0;
  let wSum = 0;
  for (const r of results) {
    const w = Number(wMap[r.evaluator] ?? 1.0);
    wSum += r.score * w;
    sumW += w;
  }
  const score = sumW > 0 ? Number((wSum / sumW).toFixed(4)) : 0;
  const threshold = Number(criteria.pass_threshold ?? 0.7);
  return { score, passed: score >= threshold, threshold, evaluator_results: results };
}

export function aggregateStatisticsBrowser(scores: number[], passedFlags: boolean[], latencies: number[] = []) {
  const n = scores.length;
  if (!n) {
    return {
      count: 0, mean: 0, median: 0, std_dev: 0, min: 0, max: 0,
      pass_rate: 0, failure_rate: 0, p50_latency_ms: 0, p95_latency_ms: 0,
      ci_95_low: 0, ci_95_high: 0,
    };
  }
  const sorted = [...scores].sort((a, b) => a - b);
  const mean = scores.reduce((a, b) => a + b, 0) / n;
  const median = n % 2 === 1 ? sorted[(n - 1) / 2] : (sorted[n / 2 - 1] + sorted[n / 2]) / 2;
  const variance = n > 1 ? scores.reduce((acc, s) => acc + (s - mean) ** 2, 0) / (n - 1) : 0;
  const std = Math.sqrt(variance);
  const passRate = passedFlags.filter(Boolean).length / n;
  const margin = n >= 2 ? 1.96 * (std / Math.sqrt(n)) : 0;
  const pct = (arr: number[], p: number) => {
    if (!arr.length) return 0;
    const s = [...arr].sort((a, b) => a - b);
    const idx = Math.min(s.length - 1, Math.max(0, Math.round((p / 100) * (s.length - 1))));
    return Number(s[idx].toFixed(2));
  };
  return {
    count: n,
    mean: Number(mean.toFixed(4)),
    median: Number(median.toFixed(4)),
    std_dev: Number(std.toFixed(4)),
    min: Number(sorted[0].toFixed(4)),
    max: Number(sorted[n - 1].toFixed(4)),
    pass_rate: Number(passRate.toFixed(4)),
    failure_rate: Number((1 - passRate).toFixed(4)),
    p50_latency_ms: pct(latencies, 50),
    p95_latency_ms: pct(latencies, 95),
    ci_95_low: Number(Math.max(0, mean - margin).toFixed(4)),
    ci_95_high: Number(Math.min(1, mean + margin).toFixed(4)),
  };
}
