import { useEffect, useRef, useState } from 'react';
import Editor, { DiffEditor, OnMount } from '@monaco-editor/react';
import { AlertTriangle, CheckCircle2, Info, Sparkles, Stethoscope } from 'lucide-react';
import { apiFetch } from '../services/api';
import { AnalyzeResponse, PromptIssue } from '../types/api';
import { Badge, Button, Card, CopyButton, PageHeader } from '../components/ui';

const DEFAULT_PROMPT = `Could you please maybe summarize the following customer email {{email}} and stuff?
Make it brief and concise, but also detailed and comprehensive.
Also send back good output.`;

const TASK_TYPES = ['general', 'classification', 'extraction', 'summarization', 'qa', 'math', 'json', 'coding', 'support'];

export function PromptDoctorPage() {
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT);
  const [taskType, setTaskType] = useState('classification');
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showDiff, setShowDiff] = useState(false);
  const editorRef = useRef<Parameters<OnMount>[0] | null>(null);
  const monacoRef = useRef<Parameters<OnMount>[1] | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const applyMarkers = (issues: PromptIssue[]) => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;
    const model = editor.getModel();
    if (!model) return;

    const markers = issues.map((iss) => ({
      startLineNumber: Math.max(1, iss.start_line),
      endLineNumber: Math.max(1, iss.end_line),
      startColumn: Math.max(1, iss.start_col),
      endColumn: Math.max(2, iss.end_col),
      message: `[${iss.severity.toUpperCase()}] ${iss.title}\n${iss.recommendation}`,
      severity:
        iss.severity === 'critical' || iss.severity === 'high'
          ? monaco.MarkerSeverity.Error
          : iss.severity === 'medium'
          ? monaco.MarkerSeverity.Warning
          : monaco.MarkerSeverity.Info,
    }));
    monaco.editor.setModelMarkers(model, 'prompt-doctor', markers);

    decorationsRef.current = editor.deltaDecorations(
      decorationsRef.current,
      issues.map((iss) => ({
        range: new monaco.Range(iss.start_line, iss.start_col, iss.end_line, Math.max(iss.start_col + 1, iss.end_col)),
        options: {
          className: iss.severity === 'critical' || iss.severity === 'high' ? 'monaco-issue-critical' : 'monaco-issue-highlight',
          hoverMessage: { value: `**${iss.title}** (${iss.severity})\n\n${iss.recommendation}` },
        },
      }))
    );
  };

  const runAnalysis = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiFetch<AnalyzeResponse>('/api/v1/prompts/analyze', {
        method: 'POST',
        body: JSON.stringify({ prompt, task_type: taskType }),
      });
      setResult(res);
      applyMarkers(res.issues);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Analysis failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (result) applyMarkers(result.issues);
  }, [result]);

  const jumpToIssue = (iss: PromptIssue) => {
    editorRef.current?.revealLineInCenter(iss.start_line);
    editorRef.current?.setPosition({ lineNumber: iss.start_line, column: iss.start_col });
    editorRef.current?.focus();
  };

  const sevVariant = (s: string) =>
    s === 'critical' || s === 'high' ? 'danger' : s === 'medium' ? 'warning' : 'info';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Prompt Doctor"
        description="Deterministic 16-category prompt diagnostics with Monaco inline issue highlighting and side-by-side improved drafts."
        badge={<Badge variant="demo">Deterministic · No API Key Required</Badge>}
        actions={
          <>
            <select
              value={taskType}
              onChange={(e) => setTaskType(e.target.value)}
              aria-label="Task type"
              className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-1.5 text-sm"
            >
              {TASK_TYPES.map((t) => (
                <option key={t} value={t}>{t.toUpperCase()}</option>
              ))}
            </select>
            <Button onClick={runAnalysis} disabled={loading}>
              <Stethoscope className="w-4 h-4" />
              {loading ? 'Analyzing…' : 'Run Analysis'}
            </Button>
          </>
        }
      />

      {error && (
        <div className="rounded-lg border border-rose-300 bg-rose-50 dark:bg-rose-500/10 dark:border-rose-500/30 p-3 text-sm text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2 space-y-4">
          <Card className="overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-200 dark:border-zinc-800 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-600 dark:text-zinc-300">
                <span>{showDiff ? 'Original vs. Improved Diff' : 'Prompt Editor (Monaco)'}</span>
                {result && <Badge variant="neutral">~{result.token_estimate} tokens</Badge>}
              </div>
              <div className="flex items-center gap-2">
                {result?.improved_prompt && (
                  <>
                    <Button variant="secondary" size="sm" onClick={() => setShowDiff(!showDiff)}>
                      {showDiff ? 'Edit Prompt' : 'Compare Diff'}
                    </Button>
                    <CopyButton text={result.improved_prompt} label="Copy Improved" />
                  </>
                )}
              </div>
            </div>
            <div className="h-[340px]">
              {showDiff && result ? (
                <DiffEditor
                  original={prompt}
                  modified={result.improved_prompt}
                  language="markdown"
                  theme="vs-dark"
                  keepCurrentOriginalModel
                  keepCurrentModifiedModel
                  options={{ readOnly: true, minimap: { enabled: false }, fontSize: 13, wordWrap: 'on' }}
                />
              ) : (
                <Editor
                  value={prompt}
                  onChange={(val) => setPrompt(val || '')}
                  language="markdown"
                  theme="vs-dark"
                  onMount={(ed, mon) => {
                    editorRef.current = ed;
                    monacoRef.current = mon;
                  }}
                  options={{
                    minimap: { enabled: false },
                    fontSize: 13,
                    wordWrap: 'on',
                    lineNumbers: 'on',
                    scrollBeyondLastLine: false,
                  }}
                />
              )}
            </div>
          </Card>

          {result && (
            <Card className="p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-500" />
                  Detected Issues ({result.issues.length})
                </h2>
                <span className="text-xs text-slate-500 dark:text-zinc-400">Click an issue to highlight in editor</span>
              </div>
              <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
                {result.issues.length === 0 ? (
                  <div className="flex items-center gap-2 text-sm text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="w-4 h-4" /> No structural issues detected by deterministic rules.
                  </div>
                ) : (
                  result.issues.map((iss) => (
                    <button
                      key={iss.id}
                      onClick={() => jumpToIssue(iss)}
                      className="w-full text-left rounded-lg border border-slate-200 dark:border-zinc-800 hover:border-indigo-400 dark:hover:border-indigo-500/60 p-3 transition-colors space-y-1 bg-slate-50/50 dark:bg-zinc-950/50"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold">{iss.title}</span>
                        <div className="flex items-center gap-1.5">
                          <Badge variant={sevVariant(iss.severity)}>{iss.severity}</Badge>
                          <span className="text-[10px] font-mono text-slate-500">L{iss.start_line}</span>
                        </div>
                      </div>
                      <p className="text-xs text-slate-600 dark:text-zinc-400">{iss.description}</p>
                      <p className="text-xs text-emerald-700 dark:text-emerald-400">
                        <strong>Fix:</strong> {iss.recommendation}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-zinc-500 italic">{iss.explanation}</p>
                    </button>
                  ))
                )}
              </div>
            </Card>
          )}
        </div>

        {/* Scores sidebar */}
        <div className="space-y-4">
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-slate-500">Overall Score</span>
              {result && (
                <Badge variant={result.security_risk_level === 'critical' || result.security_risk_level === 'high' ? 'danger' : result.security_risk_level === 'medium' ? 'warning' : 'success'}>
                  Security: {result.security_risk_level}
                </Badge>
              )}
            </div>
            <div className="text-4xl font-bold font-mono text-indigo-500">
              {result ? `${result.overall_score.toFixed(1)}` : '—'}
              <span className="text-lg text-slate-400 font-normal"> / 100</span>
            </div>

            {result && (
              <div className="space-y-2.5 pt-2 border-t border-slate-200 dark:border-zinc-800">
                {Object.entries(result.scores).map(([k, v]) => (
                  <div key={k} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="capitalize text-slate-600 dark:text-zinc-300">{k.replace(/_/g, ' ')}</span>
                      <span className="font-mono font-medium">{v.toFixed(0)}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-200 dark:bg-zinc-800 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${v >= 80 ? 'bg-emerald-500' : v >= 60 ? 'bg-amber-500' : 'bg-rose-500'}`}
                        style={{ width: `${Math.max(2, v)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {result && (
              <Button className="w-full" variant="secondary" onClick={() => { setPrompt(result.improved_prompt); setShowDiff(false); }}>
                <Sparkles className="w-4 h-4" /> Apply Improved Draft
              </Button>
            )}
          </Card>

          <Card className="p-4 space-y-2 text-xs text-slate-600 dark:text-zinc-400">
            <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-zinc-100">
              <Info className="w-4 h-4 text-sky-500" />
              Scoring Methodology & Honesty Note
            </div>
            <p>
              {result?.methodology.disclaimer ||
                'Heuristic scores measure structural prompt quality indicators using deterministic rules. They are NOT scientifically validated measurements of model accuracy.'}
            </p>
            <code className="block text-[10px] font-mono bg-slate-100 dark:bg-zinc-950 p-2 rounded">
              {result?.methodology.formula || 'overall = 0.20*clarity + 0.20*specificity + 0.15*context + 0.15*output + 0.10*conciseness + 0.12*reliability + 0.08*security'}
            </code>
          </Card>
        </div>
      </div>
    </div>
  );
}
