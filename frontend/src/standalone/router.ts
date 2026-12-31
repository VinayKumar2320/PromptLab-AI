/**
 * Browser-side Intelligent Model Router simulator (parity port of backend/app/routing/router.py).
 */
import type { ModelInfo } from '../types/api';
import { containsSensitiveData, estimateTokens } from './promptDoctor';
import demoData from './demoData.json';

const browserExactCache = new Map<string, { output: string; cost: number; ts: number }>();

export function estimateTaskComplexityBrowser(prompt: string): [string, number] {
  const tokens = estimateTokens(prompt);
  const low = (prompt || '').toLowerCase();
  const highMarkers = ['architect', 'prove', 'multi-step', 'security audit', 'compare', 'trade-off', 'optimize', 'distributed'];
  const medMarkers = ['extract', 'json', 'schema', 'summarize', 'classify', 'analyze', 'sql', 'code', 'debug'];

  let score = 0.2;
  if (tokens > 300) score += 0.3;
  else if (tokens > 100) score += 0.15;
  const highHits = highMarkers.filter((m) => low.includes(m)).length;
  if (highHits >= 2) score += 0.55;
  else if (highHits === 1) score += 0.4;
  else if (medMarkers.some((m) => low.includes(m))) score += 0.2;

  score = Math.min(1, score);
  return [score >= 0.65 ? 'high' : score >= 0.35 ? 'medium' : 'low', Number(score.toFixed(2))];
}

export function simulateRoutingBrowser(
  prompt: string,
  opts: {
    strategy?: string;
    require_json_schema?: boolean;
    prefer_local?: boolean;
    privacy_strict?: boolean;
    max_latency_ms?: number | null;
    remaining_budget_usd?: number;
  }
) {
  const strategy = opts.strategy || 'balanced';
  const [complexity, complexityScore] = estimateTaskComplexityBrowser(prompt);
  const inTokens = Math.max(1, estimateTokens(prompt));
  const outTokens = 250;
  const sensitive = containsSensitiveData(prompt);
  const remainingBudget = opts.remaining_budget_usd ?? 5.0;

  const profiles: Record<string, { quality: number; cost: number; latency: number }> = {
    lowest_cost: { quality: 0.15, cost: 0.70, latency: 0.15 },
    lowest_latency: { quality: 0.15, cost: 0.15, latency: 0.70 },
    highest_quality: { quality: 0.80, cost: 0.10, latency: 0.10 },
    balanced: { quality: 0.45, cost: 0.30, latency: 0.25 },
    local_first: { quality: 0.35, cost: 0.40, latency: 0.25 },
  };
  const w = profiles[strategy] || profiles.balanced;

  const pool = (demoData.models as ModelInfo[]).filter((m) => m.provider !== 'custom');
  const scored: { provider: string; model: string; display_name: string; score: number; estimated_cost_usd: number; avg_latency_ms: number }[] = [];
  const rejected: { provider: string; model: string; reason: string; estimated_cost_usd: number; avg_latency_ms: number }[] = [];

  for (const m of pool) {
    const estCost = Number(((inTokens / 1_000_000) * m.input_cost_per_1m + (outTokens / 1_000_000) * m.output_cost_per_1m).toFixed(7));
    let reason: string | null = null;
    if ((opts.privacy_strict || sensitive) && !(m.is_local || m.is_demo)) {
      reason = 'Blocked by privacy preference (sensitive data requires local or demo execution).';
    } else if (opts.require_json_schema && !m.supports_json_schema) {
      reason = 'Model does not support JSON Schema output.';
    } else if (estCost > remainingBudget) {
      reason = `Estimated cost $${estCost.toFixed(5)} exceeds remaining budget.`;
    } else if (opts.max_latency_ms != null && m.avg_latency_ms > opts.max_latency_ms) {
      reason = `Avg latency ${m.avg_latency_ms}ms exceeds SLA ${opts.max_latency_ms}ms.`;
    }

    if (reason) {
      rejected.push({ provider: m.provider, model: m.id, reason, estimated_cost_usd: estCost, avg_latency_ms: m.avg_latency_ms });
      continue;
    }

    const costNorm = Math.max(0, 1 - Math.min(1, estCost / 0.005));
    const latNorm = Math.max(0, 1 - Math.min(1, m.avg_latency_ms / 1800));
    let qualFit = m.quality_tier;
    if (complexity === 'low' && m.quality_tier > 0.88) qualFit -= 0.06;
    if (complexity === 'high' && m.quality_tier < 0.80) qualFit -= 0.15;

    let total = w.quality * qualFit + w.cost * costNorm + w.latency * latNorm;
    if ((strategy === 'local_first' || opts.prefer_local) && m.is_local) total += 0.25;

    scored.push({
      provider: m.provider,
      model: m.id,
      display_name: m.display_name,
      score: Number(total.toFixed(4)),
      estimated_cost_usd: estCost,
      avg_latency_ms: m.avg_latency_ms,
    });
  }

  scored.sort((a, b) => b.score - a.score);
  const winner = scored[0] || { provider: 'demo', model: 'recorded-balanced-demo', display_name: 'Recorded Balanced Demo', score: 0, estimated_cost_usd: 0, avg_latency_ms: 520 };
  const maxCost = scored.length ? Math.max(...scored.map((c) => c.estimated_cost_usd)) : 0;
  const savings = Number(Math.max(0, maxCost - winner.estimated_cost_usd).toFixed(7));

  for (const r of scored.slice(1, 6)) {
    rejected.push({
      provider: r.provider,
      model: r.model,
      reason: `Lower composite score (${r.score.toFixed(3)} vs ${winner.score.toFixed(3)}) under '${strategy}' policy.`,
      estimated_cost_usd: r.estimated_cost_usd,
      avg_latency_ms: r.avg_latency_ms,
    });
  }

  return {
    selected_provider: winner.provider,
    selected_model: winner.model,
    display_name: winner.display_name,
    strategy,
    task_complexity: complexity,
    complexity_score: complexityScore,
    sensitive_data_detected: sensitive,
    estimated_cost_usd: winner.estimated_cost_usd,
    estimated_savings_usd: savings,
    avg_latency_ms: winner.avg_latency_ms,
    fallback_triggered: scored.length === 0,
    rationale: `[Browser Simulation] Selected ${winner.provider}/${winner.model} (score ${winner.score.toFixed(3)}) for ${complexity}-complexity request using '${strategy}' strategy. Savings: $${savings.toFixed(6)}.`,
    ranked_candidates: scored.slice(0, 6),
    rejected_alternatives: rejected.slice(0, 10),
    mode: 'browser_simulation',
  };
}

export function executeRoutingBrowser(prompt: string, opts: Parameters<typeof simulateRoutingBrowser>[1]) {
  const decision = simulateRoutingBrowser(prompt, opts);
  const sensitive = containsSensitiveData(prompt);
  const key = `${decision.selected_model}||${prompt}`;
  if (!sensitive && browserExactCache.has(key)) {
    const hit = browserExactCache.get(key)!;
    return {
      decision,
      cache_hit: true,
      cache_type: 'exact_browser_memory',
      output: hit.output,
    };
  }
  const output = `[BROWSER DEMO SIMULATION — ${decision.selected_provider}/${decision.selected_model}]\nNo live backend connected. This response demonstrates deterministic policy routing and caching.\nSelected rationale: ${decision.rationale}`;
  if (!sensitive) {
    browserExactCache.set(key, { output, cost: decision.estimated_cost_usd, ts: Date.now() });
  }
  return {
    decision,
    cache_hit: false,
    cache_type: sensitive ? 'bypassed_sensitive' : 'miss',
    output,
  };
}
