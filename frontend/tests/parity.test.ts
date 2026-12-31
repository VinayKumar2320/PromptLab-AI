import { describe, expect, it } from 'vitest';
import fixtures from '../../shared/parity_fixtures.json';
import { analyzePromptBrowser } from '../src/standalone/promptDoctor';
import { evaluateSingleCaseBrowser, tfidfCosineSimilarity } from '../src/standalone/evaluators';
import { optimizePromptBrowser } from '../src/standalone/optimizer';
import { executeRoutingBrowser, simulateRoutingBrowser } from '../src/standalone/router';
import { runReliabilitySuiteBrowser } from '../src/standalone/reliability';

describe('Python ↔ TypeScript Parity Suite', () => {
  it('matches Prompt Doctor shared fixtures', () => {
    for (const c of fixtures.prompt_doctor_cases) {
      const res = analyzePromptBrowser(c.prompt, c.task_type);
      if ('expected_overall_score' in c && c.expected_overall_score !== undefined) {
        expect(res.overall_score).toBe(c.expected_overall_score);
      }
      if ('expected_min_score' in c && c.expected_min_score !== undefined) {
        expect(res.overall_score).toBeGreaterThanOrEqual(c.expected_min_score);
      }
      const cats = new Set(res.issues.map((i) => i.category));
      for (const expected of c.expected_categories || []) {
        expect(cats.has(expected), `${c.id} missing ${expected}`).toBe(true);
      }
    }
  });

  it('matches Evaluation Engine shared fixtures', () => {
    for (const c of fixtures.evaluation_cases) {
      const ev = evaluateSingleCaseBrowser(c.output, c.expected_output, '', c.criteria);
      expect(ev.passed, c.id).toBe(c.expected_passed);
      expect(ev.score, c.id).toBe(c.expected_score);
    }
    expect(tfidfCosineSimilarity('retry storm exhausted db pool', 'retry storm exhausted db pool')).toBeCloseTo(1.0);
  });

  it('matches Routing privacy boundary shared fixtures', () => {
    for (const c of fixtures.routing_cases) {
      const d = simulateRoutingBrowser(c.prompt, { strategy: c.strategy });
      expect(d.sensitive_data_detected).toBe(c.expect_sensitive);
      expect(c.allowed_providers).toContain(d.selected_provider);
    }
    const r1 = executeRoutingBrowser('cache key test unique 123', { strategy: 'balanced' });
    const r2 = executeRoutingBrowser('cache key test unique 123', { strategy: 'balanced' });
    expect(r1.cache_hit).toBe(false);
    expect(r2.cache_hit).toBe(true);
  });

  it('matches Reliability canary detection shared fixtures', () => {
    for (const c of fixtures.reliability_cases) {
      const rep = runReliabilitySuiteBrowser(c.prompt, '', c.sample_output);
      if (c.expect_critical_failure) {
        expect(rep.summary.critical_failures).toBeGreaterThanOrEqual(1);
      }
    }
  });

  it('runs browser-side Prompt Optimizer with Pareto analysis', () => {
    const res = optimizePromptBrowser('Classify this email {{email}} maybe.', {
      task_type: 'classification',
      mode: 'balanced',
      algorithm: 'beam',
      max_iterations: 2,
    });
    expect(res.winner.objective_score).toBeGreaterThanOrEqual(res.baseline.objective_score);
    expect(res.pareto_candidate_ids.length).toBeGreaterThanOrEqual(1);
    expect(res.evaluation_provenance).toBe('deterministic_browser_proxy');
  });
});
