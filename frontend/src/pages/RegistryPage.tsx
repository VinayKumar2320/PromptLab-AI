import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { DiffEditor } from '@monaco-editor/react';
import { GitBranch, Plus } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

interface PromptItem {
  id: string;
  name: string;
  task_type: string;
  is_builtin: boolean;
  version_count: number;
  latest_quality_score: number | null;
  latest_version_number: number;
}

interface VersionDetail {
  id: string;
  version_number: number;
  content: string;
  variables: string[];
  change_note: string;
  quality_score: number | null;
  is_production: boolean;
}

export function RegistryPage() {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [content, setContent] = useState('Summarize {{document}} for {{audience}} in 3 bullets.');
  const [testVars, setTestVars] = useState('{"document":"API v2 migration notes","audience":"backend engineers"}');
  const [rendered, setRendered] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: ['prompts'],
    queryFn: () => apiFetch<{ prompts: PromptItem[] }>('/api/v1/prompts'),
  });

  const activeId = selectedId || listQuery.data?.prompts[0]?.id || null;

  const versionsQuery = useQuery({
    queryKey: ['prompt-versions', activeId],
    queryFn: () => apiFetch<{ prompt: PromptItem; versions: VersionDetail[] }>(`/api/v1/prompts/${activeId}/versions`),
    enabled: Boolean(activeId),
  });

  const createPrompt = async () => {
    if (!name.trim()) return;
    const res = await apiFetch<{ id: string }>('/api/v1/prompts', {
      method: 'POST',
      body: JSON.stringify({ name, content, task_type: 'general' }),
    });
    setName('');
    setSelectedId(res.id);
    qc.invalidateQueries({ queryKey: ['prompts'] });
  };

  const testRender = async () => {
    const v = versionsQuery.data?.versions[0];
    if (!v) return;
    try {
      const vars = JSON.parse(testVars);
      const res = await apiFetch<{ rendered: string; missing_variables: string[] }>('/api/v1/prompts/render', {
        method: 'POST',
        body: JSON.stringify({ template: v.content, variables: vars }),
      });
      setRendered(
        res.missing_variables.length
          ? `Missing variables: ${res.missing_variables.join(', ')}\n\n${res.rendered}`
          : res.rendered
      );
    } catch {
      setRendered('Invalid JSON variables object.');
    }
  };

  const versions = versionsQuery.data?.versions || [];
  const latest = versions[0];
  const previous = versions[1] || latest;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Prompt Registry & Version Control"
        description="Git-inspired prompt versioning with Monaco side-by-side diffs, quality tracking, and safe {{variable}} template rendering."
      />

      <Card className="p-4 flex flex-col sm:flex-row gap-3">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New prompt artifact name..." className="sm:w-64 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm" />
        <input value={content} onChange={(e) => setContent(e.target.value)} placeholder="Prompt template with {{variables}}..." className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono" />
        <Button onClick={createPrompt}><Plus className="w-4 h-4" /> Save Prompt</Button>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        <div className="space-y-2.5">
          {(listQuery.data?.prompts || []).map((p) => (
            <button
              key={p.id}
              onClick={() => setSelectedId(p.id)}
              className={`w-full text-left rounded-xl border p-3.5 space-y-1 transition-colors ${
                activeId === p.id ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10' : 'border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900/70'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-xs truncate">{p.name}</span>
                <Badge variant={p.is_builtin ? 'demo' : 'info'}>v{p.latest_version_number}</Badge>
              </div>
              <div className="text-[11px] font-mono text-slate-500">
                {p.task_type} · Score {p.latest_quality_score?.toFixed(1) ?? '—'}
              </div>
            </button>
          ))}
        </div>

        <div className="lg:col-span-3 space-y-4">
          {latest && previous && (
            <>
              <Card className="overflow-hidden">
                <div className="px-4 py-2.5 border-b border-slate-200 dark:border-zinc-800 flex items-center justify-between text-xs">
                  <span className="font-semibold flex items-center gap-1.5">
                    <GitBranch className="w-4 h-4 text-indigo-500" />
                    Diff: v{previous.version_number} ({previous.quality_score?.toFixed(1)}) → v{latest.version_number} ({latest.quality_score?.toFixed(1)})
                  </span>
                  {latest.is_production && <Badge variant="success">Production</Badge>}
                </div>
                <div className="h-[300px]">
                  <DiffEditor
                    original={previous.content}
                    modified={latest.content}
                    language="markdown"
                    theme="vs-dark"
                    keepCurrentOriginalModel
                    keepCurrentModifiedModel
                    options={{ readOnly: true, minimap: { enabled: false }, fontSize: 12, wordWrap: 'on' }}
                  />
                </div>
              </Card>

              <Card className="p-4 space-y-3">
                <div className="text-xs font-semibold">Safe Template Renderer Tester (No code execution)</div>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input value={testVars} onChange={(e) => setTestVars(e.target.value)} className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-950 px-3 py-2 text-xs font-mono" />
                  <Button variant="secondary" size="sm" onClick={testRender}>Render</Button>
                </div>
                {rendered && <pre className="text-xs font-mono bg-slate-950 text-zinc-100 p-3 rounded-lg whitespace-pre-wrap">{rendered}</pre>}
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
