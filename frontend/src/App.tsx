import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { LandingPage } from './pages/LandingPage';

const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const PromptDoctorPage = lazy(() => import('./pages/PromptDoctorPage').then((m) => ({ default: m.PromptDoctorPage })));
const OptimizerPage = lazy(() => import('./pages/OptimizerPage').then((m) => ({ default: m.OptimizerPage })));
const PlaygroundPage = lazy(() => import('./pages/PlaygroundPage').then((m) => ({ default: m.PlaygroundPage })));
const DatasetsPage = lazy(() => import('./pages/DatasetsPage').then((m) => ({ default: m.DatasetsPage })));
const EvaluationsPage = lazy(() => import('./pages/EvaluationsPage').then((m) => ({ default: m.EvaluationsPage })));
const BenchmarksPage = lazy(() => import('./pages/BenchmarksPage').then((m) => ({ default: m.BenchmarksPage })));
const RouterPage = lazy(() => import('./pages/RouterPage').then((m) => ({ default: m.RouterPage })));
const ReliabilityPage = lazy(() => import('./pages/ReliabilityPage').then((m) => ({ default: m.ReliabilityPage })));
const RegistryPage = lazy(() => import('./pages/RegistryPage').then((m) => ({ default: m.RegistryPage })));
const RegressionPage = lazy(() => import('./pages/RegressionPage').then((m) => ({ default: m.RegressionPage })));
const ObservabilityPage = lazy(() => import('./pages/ObservabilityPage').then((m) => ({ default: m.ObservabilityPage })));
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const DocsPage = lazy(() => import('./pages/DocsPage').then((m) => ({ default: m.DocsPage })));

function PageLoader() {
  return (
    <div className="flex items-center justify-center py-20 text-sm text-slate-500 dark:text-zinc-400">
      Loading module…
    </div>
  );
}

export default function App() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route element={<Layout />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/prompt-doctor" element={<PromptDoctorPage />} />
          <Route path="/optimizer" element={<OptimizerPage />} />
          <Route path="/playground" element={<PlaygroundPage />} />
          <Route path="/datasets" element={<DatasetsPage />} />
          <Route path="/evaluations" element={<EvaluationsPage />} />
          <Route path="/benchmarks" element={<BenchmarksPage />} />
          <Route path="/router" element={<RouterPage />} />
          <Route path="/reliability" element={<ReliabilityPage />} />
          <Route path="/registry" element={<RegistryPage />} />
          <Route path="/regression" element={<RegressionPage />} />
          <Route path="/observability" element={<ObservabilityPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/docs" element={<DocsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
