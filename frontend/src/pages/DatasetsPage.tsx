import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Database, Download, Plus, Upload } from 'lucide-react';
import { apiFetch, getApiBase, getSessionId } from '../services/api';
import { DatasetSummary } from '../types/api';
import { Badge, Button, Card, PageHeader } from '../components/ui';

export function DatasetsPage() {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newName, setNewName] = useState('');
  const [newCategory, setNewCategory] = useState('classification');
  const [msg, setMsg] = useState('');

  const listQuery = useQuery({
    queryKey: ['datasets'],
    queryFn: () => apiFetch<{ datasets: DatasetSummary[] }>('/api/v1/datasets'),
  });

  const detailQuery = useQuery({
    queryKey: ['dataset-detail', selectedId],
    queryFn: () =>
      apiFetch<{
        dataset: DatasetSummary;
        cases: { id: string; external_id: string; input_variables: Record<string, unknown>; expected_output: string; split: string; difficulty: string; has_recorded_responses: boolean }[];
      }>(`/api/v1/datasets/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const handleCreate = async () => {
    if (!newName.trim()) return;
    const res = await apiFetch<{ id: string }>('/api/v1/datasets', {
      method: 'POST',
      body: JSON.stringify({
        name: newName,
        task_category: newCategory,
        cases: [{ external_id: 'CASE-01', input_variables: { text: 'Sample input' }, expected_output: 'expected', split: 'dev' }],
      }),
    });
    setNewName('');
    setSelectedId(res.id);
    setMsg('Created custom dataset.');
    qc.invalidateQueries({ queryKey: ['datasets'] });
  };

  const handleUpload = async (file: File | null) => {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await apiFetch<{ id: string; case_count: number }>(
      `/api/v1/datasets/import?name=${encodeURIComponent(file.name.replace(/\.[^.]+$/, ''))}&task_category=${newCategory}`,
      { method: 'POST', body: fd }
    );
    setSelectedId(res.id);
    setMsg(`Imported ${res.case_count} test cases.`);
    qc.invalidateQueries({ queryKey: ['datasets'] });
  };

  const addSynthetic = async (id: string) => {
    await apiFetch(`/api/v1/datasets/${id}/synthetic`, {
      method: 'POST',
      body: JSON.stringify({ count: 5, task_category: newCategory }),
    });
    qc.invalidateQueries({ queryKey: ['datasets'] });
    qc.invalidateQueries({ queryKey: ['dataset-detail', id] });
    setMsg('Added 5 synthetic test cases.');
  };

  const downloadExport = async (id: string, fmt: string) => {
    const res = await fetch(`${getApiBase()}/api/v1/datasets/${id}/export?format=${fmt}`, {
      headers: { 'X-Session-Id': getSessionId() },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `dataset-${id.slice(0, 8)}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Datasets"
        description="10 preloaded MIT-licensed synthetic datasets plus CSV/JSON/JSONL upload, synthetic generation, dev/test splits, and export."
        badge={<Badge variant="demo">{listQuery.data?.datasets.length ?? 0} Available</Badge>}
      />

      <Card className="p-4 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
        <input
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          placeholder="New dataset name..."
          className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm"
        />
        <select value={newCategory} onChange={(e) => setNewCategory(e.target.value)} className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-sm">
          {['classification', 'sentiment', 'extraction', 'qa', 'summarization', 'math', 'json', 'security', 'support', 'general'].map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <Button onClick={handleCreate}><Plus className="w-4 h-4" /> Create</Button>
        <label className="cursor-pointer inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 dark:border-zinc-700 px-3.5 py-2 text-sm font-medium hover:bg-slate-100 dark:hover:bg-zinc-800">
          <Upload className="w-4 h-4" /> Import CSV/JSONL
          <input type="file" accept=".csv,.json,.jsonl" className="hidden" onChange={(e) => handleUpload(e.target.files?.[0] || null)} />
        </label>
      </Card>
      {msg && <p className="text-xs text-emerald-600 dark:text-emerald-400">{msg}</p>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-2.5 max-h-[600px] overflow-y-auto pr-1">
          {(listQuery.data?.datasets || []).map((ds) => (
            <button
              key={ds.id}
              onClick={() => setSelectedId(ds.id)}
              className={`w-full text-left rounded-xl border p-4 transition-colors space-y-1.5 ${
                selectedId === ds.id
                  ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                  : 'border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900/70 hover:border-slate-300 dark:hover:border-zinc-700'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-sm truncate">{ds.name}</span>
                <Badge variant={ds.is_builtin ? 'demo' : 'info'}>{ds.is_builtin ? 'Built-in' : 'Custom'}</Badge>
              </div>
              <p className="text-xs text-slate-500 dark:text-zinc-400 line-clamp-2">{ds.description}</p>
              <div className="flex items-center justify-between text-[11px] font-mono text-slate-500">
                <span>{ds.task_category} · {ds.case_count} cases</span>
                <span>{ds.license}</span>
              </div>
            </button>
          ))}
        </div>

        <Card className="lg:col-span-2 p-5 space-y-4">
          {!detailQuery.data ? (
            <div className="text-center py-16 text-slate-500 text-sm flex flex-col items-center gap-2">
              <Database className="w-8 h-8 opacity-50" />
              Select a dataset to inspect test cases, provenance, and export options.
            </div>
          ) : (
            <>
              <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
                <div>
                  <h2 className="text-lg font-bold">{detailQuery.data.dataset.name}</h2>
                  <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">{detailQuery.data.dataset.provenance}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {!detailQuery.data.dataset.is_builtin && (
                    <Button variant="secondary" size="sm" onClick={() => addSynthetic(detailQuery.data!.dataset.id)}>
                      +5 Synthetic
                    </Button>
                  )}
                  <Button variant="secondary" size="sm" onClick={() => downloadExport(detailQuery.data!.dataset.id, 'json')}>
                    <Download className="w-3.5 h-3.5" /> JSON
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => downloadExport(detailQuery.data!.dataset.id, 'csv')}>
                    <Download className="w-3.5 h-3.5" /> CSV
                  </Button>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-slate-500 border-b border-slate-200 dark:border-zinc-800">
                      <th className="pb-2">ID</th>
                      <th className="pb-2">Split</th>
                      <th className="pb-2">Input Variables</th>
                      <th className="pb-2">Expected Output</th>
                      <th className="pb-2 text-center">Recorded</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-zinc-800/60">
                    {detailQuery.data.cases.map((tc) => (
                      <tr key={tc.id}>
                        <td className="py-2.5 font-mono font-medium pr-2">{tc.external_id}</td>
                        <td className="py-2.5 pr-2"><Badge variant={tc.split === 'test' ? 'warning' : 'neutral'}>{tc.split}</Badge></td>
                        <td className="py-2.5 font-mono text-[11px] max-w-xs truncate pr-2">{JSON.stringify(tc.input_variables)}</td>
                        <td className="py-2.5 font-mono text-[11px] max-w-xs truncate pr-2">{tc.expected_output}</td>
                        <td className="py-2.5 text-center">{tc.has_recorded_responses ? <Badge variant="success">Yes</Badge> : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
}
