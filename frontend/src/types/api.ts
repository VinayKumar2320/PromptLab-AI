export type ExecutionMode = 'instant_demo' | 'free_tier' | 'byok_live' | 'local_ollama' | 'custom_endpoint';

export interface PromptIssue {
  id: string;
  category: string;
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info';
  title: string;
  description: string;
  recommendation: string;
  explanation: string;
  start_line: number;
  end_line: number;
  start_col: number;
  end_col: number;
  excerpt: string;
}

export interface AnalyzeResponse {
  overall_score: number;
  scores: Record<string, number>;
  security_risk_level: string;
  issues: PromptIssue[];
  token_estimate: number;
  word_count: number;
  improved_prompt: string;
  improved_token_estimate?: number;
  methodology: {
    disclaimer: string;
    weights: Record<string, number>;
    formula: string;
  };
  analysis_mode: string;
  score_deductions: { dimension: string; points: number; reason: string }[];
  analysis_id?: string;
  trace_id?: string;
}

export interface OptimizerCandidate {
  id: string;
  prompt: string;
  strategies: string[];
  iteration: number;
  dev_score: number;
  test_score: number | null;
  structural_score: number;
  structure_score: number;
  security_score: number;
  token_estimate: number;
  token_delta: number;
  estimated_cost_per_1k_usd: number;
  cost_delta_per_1k_usd: number;
  estimated_latency_ms: number;
  objective_score: number;
  is_pareto: boolean;
  failures: string[];
}

export interface OptimizeResponse {
  mode: string;
  algorithm: string;
  task_type: string;
  evaluation_provenance: string;
  provenance_note: string;
  dev_case_count: number;
  test_case_count: number;
  baseline: OptimizerCandidate;
  winner: OptimizerCandidate;
  score_improvement: number;
  test_score_improvement: number;
  token_delta: number;
  cost_delta_per_1k_usd: number;
  pareto_candidate_ids: string[];
  iteration_history: {
    iteration: number;
    best_candidate_id: string;
    best_dev_score: number;
    best_objective: number;
    candidates_evaluated: number;
  }[];
  candidates: OptimizerCandidate[];
  selection_rationale: string;
}

export interface ProviderInfo {
  id: string;
  display_name: string;
  requires_api_key: boolean;
  supports_discovery: boolean;
  default_base_url: string;
  docs_url: string;
  has_session_key: boolean;
  key_preview: string | null;
  circuit_breaker: { state: string; failures: number };
  model_count: number;
  enabled: boolean;
}

export interface ModelInfo {
  id: string;
  provider: string;
  display_name: string;
  context_window: number;
  input_cost_per_1m: number;
  output_cost_per_1m: number;
  supports_json_schema: boolean;
  supports_streaming: boolean;
  is_local: boolean;
  is_demo: boolean;
  quality_tier: number;
  avg_latency_ms: number;
  discovery_source: string;
  recommended_min_ram_gb: number;
}

export interface DatasetSummary {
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
}

export interface ExperimentSummary {
  id: string;
  name: string;
  status: string;
  execution_mode: string;
  is_builtin: boolean;
  progress_completed: number;
  progress_total: number;
  total_tokens: number;
  total_cost_usd: number;
  overall_score: number;
  pass_rate: number;
  created_at: string;
}

export interface PlaygroundResult {
  provider: string;
  model: string;
  output: string;
  status: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  ttft_ms: number | null;
  latency_ms: number;
  estimated_cost_usd: number;
  retry_count: number;
  error_message: string | null;
  metric_provenance: Record<string, string>;
}

export interface ReliabilityCheck {
  id: string;
  category: string;
  title: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  passed: boolean;
  reproducible_input: string;
  observed_behavior: string;
  expected_behavior: string;
  mitigation: string;
}

export interface ReliabilityReport {
  id?: string;
  name?: string;
  execution_mode: string;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  security_score: number;
  disclaimer?: string;
  summary: {
    by_severity: Record<string, { passed: number; failed: number }>;
    critical_failures: number;
    high_failures: number;
    canary_used: string;
  };
  results: ReliabilityCheck[];
  created_at?: string;
}
