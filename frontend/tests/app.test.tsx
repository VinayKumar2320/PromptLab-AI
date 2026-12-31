import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { LandingPage } from '../src/pages/LandingPage';
import { DocsPage } from '../src/pages/DocsPage';
import { RegressionPage } from '../src/pages/RegressionPage';
import { ReliabilityPage } from '../src/pages/ReliabilityPage';

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe('PromptLab AI Frontend', () => {
  it('renders LandingPage with tagline and Launch Demo CTA', () => {
    wrap(<LandingPage />);
    expect(screen.getByText(/Test smarter prompts/i)).toBeInTheDocument();
    expect(screen.getByText(/Launch Instant Demo/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Prompt Doctor/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Intelligent Model Router/i)).toBeInTheDocument();
  });

  it('renders DocsPage with CLI and Security sections', () => {
    wrap(<DocsPage />);
    expect(screen.getByText(/CLI & Python SDK/i)).toBeInTheDocument();
    expect(screen.getByText(/Security & Threat Model Summary/i)).toBeInTheDocument();
  });

  it('renders RegressionPage with threshold gate simulator and CI snippet', () => {
    wrap(<RegressionPage />);
    expect(screen.getByText(/Threshold Gate Simulator/i)).toBeInTheDocument();
    expect(screen.getByText(/GitHub Actions CI Integration/i)).toBeInTheDocument();
  });

  it('renders ReliabilityPage with AgentGuard sandbox controls', () => {
    wrap(<ReliabilityPage />);
    expect(screen.getByText(/Run Reliability Suite/i)).toBeInTheDocument();
    expect(screen.getByText(/Load Hardened Example/i)).toBeInTheDocument();
  });
});
