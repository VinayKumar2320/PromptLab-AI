import React, { useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  BookOpen,
  CheckCircle2,
  Database,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Menu,
  Moon,
  Route,
  Settings,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Sun,
  Terminal,
  X,
} from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, getRuntimeMode, getSessionId } from '../services/api';
import { Badge } from './ui';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Overview', icon: LayoutDashboard },
  { to: '/prompt-doctor', label: 'Prompt Doctor', icon: Stethoscope },
  { to: '/optimizer', label: 'Prompt Optimizer', icon: Sparkles },
  { to: '/playground', label: 'Model Playground', icon: Terminal },
  { to: '/datasets', label: 'Datasets', icon: Database },
  { to: '/evaluations', label: 'Evaluations', icon: CheckCircle2 },
  { to: '/benchmarks', label: 'Benchmarks', icon: BarChart3 },
  { to: '/router', label: 'Model Router', icon: Route },
  { to: '/reliability', label: 'Reliability Lab', icon: ShieldCheck },
  { to: '/registry', label: 'Prompt Registry', icon: GitBranch },
  { to: '/regression', label: 'Regression Tests', icon: FlaskConical },
  { to: '/observability', label: 'Observability', icon: Activity },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/docs', label: 'Documentation', icon: BookOpen },
];

export function Layout() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));

  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiFetch<{ execution_mode: string; configured_keys: unknown[] }>('/api/v1/settings'),
    retry: 1,
    staleTime: 30_000,
  });

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle('dark', next);
  };

  const mode = settingsQuery.data?.execution_mode || 'instant_demo';
  const runtimeMode = getRuntimeMode();
  const modeLabel: Record<string, string> = {
    instant_demo: runtimeMode === 'standalone' ? 'STANDALONE DEMO' : 'INSTANT DEMO',
    free_tier: 'FREE TIER',
    byok_live: 'BYOK LIVE',
    local_ollama: 'LOCAL OLLAMA',
    custom_endpoint: 'CUSTOM ENDPOINT',
  };

  const sessionShort = getSessionId().slice(0, 8);

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="h-14 px-4 flex items-center justify-between border-b border-slate-200 dark:border-zinc-800">
        <Link to="/" className="flex items-center gap-2.5 font-bold tracking-tight text-slate-900 dark:text-white">
          <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center text-white text-xs font-mono">
            PL
          </div>
          <span>PromptLab AI</span>
        </Link>
        <button
          className="lg:hidden p-1 text-slate-500 hover:text-slate-900 dark:hover:text-white"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto p-3 space-y-0.5" aria-label="Main Navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={() => setDrawerOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                isActive
                  ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300'
                  : 'text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800/70 hover:text-slate-900 dark:hover:text-zinc-100'
              }`
            }
          >
            <Icon className="w-4 h-4 shrink-0" />
            <span className="truncate">{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="p-3 border-t border-slate-200 dark:border-zinc-800 text-[11px] text-slate-500 dark:text-zinc-500 space-y-1">
        <div className="flex items-center justify-between font-mono">
          <span>Session</span>
          <span>{sessionShort}</span>
        </div>
        <div className="text-[10px] leading-snug">
          Session-isolated storage. API keys remain in ephemeral memory only.
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-[#09090b]">
      {/* Desktop sidebar */}
      <aside className="hidden lg:flex lg:w-60 lg:flex-col lg:fixed lg:inset-y-0 border-r border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 z-30">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/50" onClick={() => setDrawerOpen(false)} />
          <aside className="relative w-64 max-w-[80vw] bg-white dark:bg-zinc-950 border-r border-slate-200 dark:border-zinc-800 z-10">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex-1 lg:pl-60 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-14 px-4 sm:px-6 flex items-center justify-between border-b border-slate-200 dark:border-zinc-800 bg-white/85 dark:bg-[#09090b]/85 backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-zinc-800"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <Badge variant={mode === 'instant_demo' ? 'demo' : 'success'}>
              <span className={`w-1.5 h-1.5 rounded-full ${mode === 'instant_demo' ? 'bg-sky-500' : 'bg-emerald-500'}`} />
              {modeLabel[mode] || mode.toUpperCase()}
            </Badge>
            <span className="hidden md:inline text-xs text-slate-500 dark:text-zinc-500">
              {mode === 'instant_demo'
                ? 'Deterministic analysis & recorded benchmarks active — zero API key required'
                : 'Live provider mode active'}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={toggleTheme}
              className="p-2 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-zinc-800 dark:text-zinc-400"
              aria-label="Toggle color theme"
            >
              {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
            <Link
              to="/settings"
              className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-200 dark:border-zinc-700 hover:bg-slate-100 dark:hover:bg-zinc-800"
            >
              <Settings className="w-3.5 h-3.5" />
              Configure Keys
            </Link>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
