import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Cpu,
  GitBranch,
  Layers,
  Route,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Terminal,
} from 'lucide-react';
import { apiFetch } from '../services/api';
import { AnalyzeResponse } from '../types/api';
import { Badge, Button, Card } from '../components/ui';

const FEATURES = [
  { icon: Stethoscope, title: 'Prompt Doctor', desc: '16-category deterministic analysis with Monaco inline highlights, transparent formulas, and instant rewrites.' },
  { icon: Sparkles, title: 'Prompt Optimizer', desc: 'Greedy, beam, and evolutionary search with dev/test splits and Pareto-front analysis across quality, latency & cost.' },
  { icon: Terminal, title: 'Multi-Model Playground', desc: 'Side-by-side comparison across 10 provider adapters including Gemini, OpenAI, Anthropic, Groq, and local Ollama.' },
  { icon: BarChart3, title: 'Automated Benchmarks', desc: 'Async experiment runner with bounded concurrency, live progress, accuracy-vs-cost scatter plots, and HTML/CSV export.' },
  { icon: Route, title: 'Intelligent Model Router', desc: 'OpenAI-compatible gateway with circuit breakers, session-isolated caching, budget limits, and explainable decisions.' },
  { icon: ShieldCheck, title: 'Reliability & Security Lab', desc: '13-check synthetic AgentGuard suite testing prompt injection, canary leakage, schema compliance, and grounding.' },
];

export function LandingPage() {
  const [sample, setSample] = useState('Maybe summarize this email {{email}} and make it good and detailed but brief.');
  const [preview, setPreview] = useState<AnalyzeResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const runPreview = async () => {
    setLoading(true);
    try {
      const res = await apiFetch<AnalyzeResponse>('/api/v1/prompts/analyze', {
        method: 'POST',
        body: JSON.stringify({ prompt: sample, task_type: 'summarization' }),
      });
      setPreview(res);
    } catch {
      setPreview(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-[#09090b] text-slate-900 dark:text-zinc-100">
      <header className="border-b border-slate-200 dark:border-zinc-800/80 bg-white/80 dark:bg-zinc-950/80 backdrop-blur sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5 font-bold tracking-tight">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center text-white text-xs font-mono">
              PL
            </div>
            <span>PromptLab AI</span>
          </div>
          <div className="flex items-center gap-3">
            <Link to="/docs" className="text-sm text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white hidden sm:inline">
              Documentation
            </Link>
            <a
              href="https://github.com/VinayKumar2320/PromptLab-AI"
              target="_blank"
              rel="noreferrer"
              className="text-sm text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white hidden sm:inline"
            >
              GitHub
            </a>
            <Link to="/dashboard">
              <Button size="sm">
                Launch Demo <ArrowRight className="w-3.5 h-3.5" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-14 sm:py-20 space-y-20">
        {/* Hero */}
        <section className="text-center space-y-6 max-w-3xl mx-auto">
          <Badge variant="demo">Open-Source · Zero API Key Required for Instant Demo</Badge>
          <h1 className="text-4xl sm:text-5xl font-bold tracking-tight leading-tight">
            Test smarter prompts.
            <br />
            <span className="bg-gradient-to-r from-indigo-500 via-violet-500 to-sky-500 bg-clip-text text-transparent">
              Build reliable AI. Optimize every inference.
            </span>
          </h1>
          <p className="text-base sm:text-lg text-slate-600 dark:text-zinc-400 leading-relaxed">
            An open-source LLM evaluation, prompt optimization, intelligent routing, and reliability
            engineering platform — uniting observability, automated regression testing, and
            security hardening in one developer-first workspace.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <Link to="/dashboard">
              <Button size="lg">
                Launch Instant Demo <ArrowRight className="w-4 h-4" />
              </Button>
            </Link>
            <Link to="/prompt-doctor">
              <Button variant="secondary" size="lg">
                <Stethoscope className="w-4 h-4" /> Open Prompt Doctor
              </Button>
            </Link>
            <Link to="/docs">
              <Button variant="ghost" size="lg">
                <BookOpen className="w-4 h-4" /> Docs & Architecture
              </Button>
            </Link>
          </div>
        </section>

        {/* Interactive live preview */}
        <section className="max-w-4xl mx-auto">
          <Card className="p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">Interactive Preview — Live Deterministic Prompt Analysis</h2>
                <p className="text-xs text-slate-500 dark:text-zinc-400">
                  Runs live via our deterministic engine (browser standalone or optional FastAPI backend) with zero external LLM calls.
                </p>
              </div>
              <Badge variant="info">No Login Required</Badge>
            </div>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                value={sample}
                onChange={(e) => setSample(e.target.value)}
                className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
                aria-label="Prompt input for quick analysis"
              />
              <Button onClick={runPreview} disabled={loading}>
                {loading ? 'Analyzing...' : 'Analyze Prompt'}
              </Button>
            </div>
            {preview && (
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 pt-2 border-t border-slate-200 dark:border-zinc-800">
                <div className="rounded-lg bg-slate-50 dark:bg-zinc-950 p-3 border border-slate-200 dark:border-zinc-800">
                  <div className="text-xs text-slate-500 dark:text-zinc-400">Overall Score</div>
                  <div className="text-2xl font-bold font-mono text-indigo-500">{preview.overall_score}/100</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-zinc-950 p-3 border border-slate-200 dark:border-zinc-800">
                  <div className="text-xs text-slate-500 dark:text-zinc-400">Issues Detected</div>
                  <div className="text-2xl font-bold font-mono text-amber-500">{preview.issues.length}</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-zinc-950 p-3 border border-slate-200 dark:border-zinc-800">
                  <div className="text-xs text-slate-500 dark:text-zinc-400">Security Risk</div>
                  <div className="text-lg font-bold font-mono uppercase">{preview.security_risk_level}</div>
                </div>
                <div className="rounded-lg bg-slate-50 dark:bg-zinc-950 p-3 border border-slate-200 dark:border-zinc-800">
                  <div className="text-xs text-slate-500 dark:text-zinc-400">Est. Tokens</div>
                  <div className="text-2xl font-bold font-mono">{preview.token_estimate}</div>
                </div>
              </div>
            )}
          </Card>
        </section>

        {/* Features Grid */}
        <section className="space-y-6">
          <div className="text-center">
            <h2 className="text-2xl font-bold tracking-tight">Built for Production AI Engineering</h2>
            <p className="text-sm text-slate-500 dark:text-zinc-400 mt-1">
              Every recommendation is backed by transparent heuristics, deterministic evaluators, or measured benchmarks.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {FEATURES.map(({ icon: Icon, title, desc }) => (
              <Card key={title} className="p-5 space-y-2.5">
                <div className="w-9 h-9 rounded-lg bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center">
                  <Icon className="w-5 h-5" />
                </div>
                <h3 className="font-semibold text-sm">{title}</h3>
                <p className="text-xs text-slate-500 dark:text-zinc-400 leading-relaxed">{desc}</p>
              </Card>
            ))}
          </div>
        </section>

        {/* Architecture */}
        <section>
          <Card className="p-6 space-y-4">
            <div className="flex items-center gap-2">
              <Layers className="w-5 h-5 text-indigo-500" />
              <h2 className="font-semibold">Modular Monolith Architecture</h2>
            </div>
            <pre className="text-xs font-mono bg-slate-950 text-zinc-200 p-4 rounded-lg overflow-x-auto leading-relaxed">
{`React + TypeScript + Monaco + Recharts
                 │
                 ▼
      FastAPI Gateway (/api/v1 & /v1/chat/completions)
  ┌──────────────┼──────────────┬──────────────┐
  ▼              ▼              ▼              ▼
Prompt Doctor  Optimizer   Eval Engine   Model Router
(16 rules)   (Beam/Evo)  (Det/Sem/Rub) (Circuit/Cache)
                 │
                 ▼
    Provider Layer: Demo · Gemini · OpenAI · Anthropic · Groq · Grok · Ollama
                 │
                 ▼
    SQLite WAL / PostgreSQL · OTel-Compatible Traces · Session-Isolated Vault`}
            </pre>
            <div className="flex flex-wrap gap-2 text-xs text-slate-500 dark:text-zinc-400">
              <span className="inline-flex items-center gap-1"><GitBranch className="w-3.5 h-3.5" /> Prompt Versioning & Diffs</span>
              <span className="inline-flex items-center gap-1"><Cpu className="w-3.5 h-3.5" /> Apple Silicon M1 Pro Optimized</span>
              <span className="inline-flex items-center gap-1"><ShieldCheck className="w-3.5 h-3.5" /> SSRF & Secret Redaction</span>
            </div>
          </Card>
        </section>
      </main>
    </div>
  );
}
