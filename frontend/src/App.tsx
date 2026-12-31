import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { LandingPage } from './pages/LandingPage';
import { DashboardPage } from './pages/DashboardPage';
import { PromptDoctorPage } from './pages/PromptDoctorPage';
import { OptimizerPage } from './pages/OptimizerPage';
import { PlaygroundPage } from './pages/PlaygroundPage';
import { DatasetsPage } from './pages/DatasetsPage';
import { EvaluationsPage } from './pages/EvaluationsPage';
import { BenchmarksPage } from './pages/BenchmarksPage';
import { RouterPage } from './pages/RouterPage';
import { ReliabilityPage } from './pages/ReliabilityPage';
import { RegistryPage } from './pages/RegistryPage';
import { RegressionPage } from './pages/RegressionPage';
import { ObservabilityPage } from './pages/ObservabilityPage';
import { SettingsPage } from './pages/SettingsPage';
import { DocsPage } from './pages/DocsPage';

export default function App() {
  return (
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
  );
}
