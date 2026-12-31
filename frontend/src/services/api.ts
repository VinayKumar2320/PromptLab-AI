import { dispatchStandalone, exportStandaloneBlob } from '../standalone/client';

const SESSION_STORAGE_KEY = 'promptlab_session_id';
const BACKEND_URL_STORAGE_KEY = 'promptlab_custom_backend_url';
const FORCE_STANDALONE_KEY = 'promptlab_force_standalone';

export type RuntimeMode = 'standalone' | 'remote_backend' | 'local_backend';
export type BackendConnectionState = 'idle' | 'checking' | 'waking' | 'connected' | 'offline' | 'standalone_forced';

export interface BackendStatusSnapshot {
  state: BackendConnectionState;
  url: string;
  version?: string;
  publicDemoMode?: boolean;
  ollamaEnabled?: boolean;
  latencyMs?: number;
  message: string;
}

const DEFAULT_ENV_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim().replace(/\/$/, '') || '';

let statusSnapshot: BackendStatusSnapshot = {
  state: DEFAULT_ENV_URL ? 'checking' : 'idle',
  url: DEFAULT_ENV_URL,
  message: DEFAULT_ENV_URL ? 'Checking remote backend…' : 'Standalone browser mode active.',
};

const listeners = new Set<(snap: BackendStatusSnapshot) => void>();
let probeStarted = false;

function notify(next: BackendStatusSnapshot) {
  statusSnapshot = next;
  listeners.forEach((fn) => fn(next));
}

export function getBackendStatus(): BackendStatusSnapshot {
  return statusSnapshot;
}

export function subscribeBackendStatus(fn: (snap: BackendStatusSnapshot) => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function getSessionId(): string {
  try {
    let existing = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!existing || existing.length < 8) {
      existing =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `sess-${Math.random().toString(36).slice(2)}-${Date.now()}`;
      localStorage.setItem(SESSION_STORAGE_KEY, existing);
    }
    return existing;
  } catch {
    return 'fallback-session-id';
  }
}

export function isStandaloneForced(): boolean {
  try {
    return localStorage.getItem(FORCE_STANDALONE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function getConfiguredBackendUrl(): string {
  if (isStandaloneForced()) return '';
  try {
    const custom = localStorage.getItem(BACKEND_URL_STORAGE_KEY);
    if (custom && custom.trim()) return custom.trim().replace(/\/$/, '');
  } catch {
    // ignore storage errors
  }
  return DEFAULT_ENV_URL;
}

export function setConfiguredBackendUrl(url: string): void {
  try {
    const cleaned = url.trim().replace(/\/$/, '');
    if (!cleaned) {
      localStorage.removeItem(BACKEND_URL_STORAGE_KEY);
      localStorage.setItem(FORCE_STANDALONE_KEY, 'true');
      notify({ state: 'standalone_forced', url: '', message: 'Standalone browser mode forced by user.' });
    } else {
      localStorage.removeItem(FORCE_STANDALONE_KEY);
      localStorage.setItem(BACKEND_URL_STORAGE_KEY, cleaned);
      probeStarted = false;
      void startBackendDiscovery(cleaned);
    }
  } catch {
    // ignore
  }
}

export function clearStandaloneForce(): void {
  try {
    localStorage.removeItem(FORCE_STANDALONE_KEY);
    localStorage.removeItem(BACKEND_URL_STORAGE_KEY);
  } catch {
    // ignore
  }
  probeStarted = false;
  if (DEFAULT_ENV_URL) void startBackendDiscovery(DEFAULT_ENV_URL);
}

export function getApiBase(): string {
  return getConfiguredBackendUrl();
}

export function getRuntimeMode(): RuntimeMode {
  const base = getConfiguredBackendUrl();
  if (!base) return 'standalone';
  if (base.includes('localhost') || base.includes('127.0.0.1')) return 'local_backend';
  return 'remote_backend';
}

export function isBackendLive(): boolean {
  return statusSnapshot.state === 'connected' && Boolean(getConfiguredBackendUrl());
}

export async function verifyBackendHealth(
  baseUrl: string,
  timeoutMs = 8000
): Promise<{ healthy: boolean; message: string; version?: string; latencyMs?: number; ollamaEnabled?: boolean; publicDemoMode?: boolean }> {
  const cleaned = baseUrl.trim().replace(/\/$/, '');
  if (!cleaned) return { healthy: false, message: 'No backend URL configured (Standalone Browser Mode active).' };
  const t0 = performance.now();
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const res = await fetch(`${cleaned}/api/v1/health`, { signal: controller.signal });
    clearTimeout(timer);
    const latencyMs = Math.round(performance.now() - t0);
    const ct = res.headers.get('content-type') || '';
    if (!res.ok) return { healthy: false, message: `HTTP ${res.status} from backend health endpoint.`, latencyMs };
    if (!ct.includes('application/json')) {
      return { healthy: false, message: `Expected JSON health response, got '${ct || 'unknown'}' (HTML fallback rejected).`, latencyMs };
    }
    const body = (await res.json()) as { status?: string; version?: string; ollama_enabled?: boolean };
    if (body.status !== 'ok') {
      return { healthy: false, message: 'Unexpected health schema: missing status="ok".', latencyMs };
    }
    return {
      healthy: true,
      version: body.version,
      latencyMs,
      ollamaEnabled: Boolean(body.ollama_enabled),
      message: `Connected to FastAPI backend v${body.version || '1.2.0'} (${latencyMs}ms).`,
    };
  } catch (err) {
    return { healthy: false, message: err instanceof Error ? err.message : 'Backend unreachable or CORS blocked.' };
  }
}

/**
 * Non-blocking bounded cold-start discovery.
 * Never blocks standalone UI interaction while Render wakes up.
 */
export async function startBackendDiscovery(overrideUrl?: string): Promise<void> {
  const target = (overrideUrl ?? getConfiguredBackendUrl()).trim().replace(/\/$/, '');
  if (!target) {
    notify({
      state: isStandaloneForced() ? 'standalone_forced' : 'idle',
      url: '',
      message: 'Standalone browser mode active.',
    });
    return;
  }
  if (probeStarted && !overrideUrl) return;
  probeStarted = true;

  const timeouts = [6000, 20000, 30000];
  for (let i = 0; i < timeouts.length; i++) {
    notify({
      state: i === 0 ? 'checking' : 'waking',
      url: target,
      message: i === 0 ? 'Checking FastAPI backend…' : `Backend waking up (attempt ${i + 1}/${timeouts.length}) — standalone demo stays active.`,
    });
    const check = await verifyBackendHealth(target, timeouts[i]);
    if (check.healthy) {
      let publicDemoMode = true;
      let ollamaEnabled = Boolean(check.ollamaEnabled);
      try {
        const sr = await fetch(`${target}/api/v1/runtime/status`);
        if (sr.ok && (sr.headers.get('content-type') || '').includes('application/json')) {
          const sbody = (await sr.json()) as { public_demo_mode?: boolean; ollama_enabled?: boolean };
          publicDemoMode = Boolean(sbody.public_demo_mode);
          ollamaEnabled = Boolean(sbody.ollama_enabled);
        }
      } catch {
        // non-fatal
      }
      notify({
        state: 'connected',
        url: target,
        version: check.version,
        latencyMs: check.latencyMs,
        publicDemoMode,
        ollamaEnabled,
        message: check.message,
      });
      return;
    }
    if (i < timeouts.length - 1) {
      await new Promise((r) => setTimeout(r, 1500 * (i + 1)));
    }
  }
  notify({
    state: 'offline',
    url: target,
    message: 'Remote backend unreachable — automatically running in standalone browser mode.',
  });
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const base = getConfiguredBackendUrl();
  // Use standalone immediately when unconfigured, forced, or known offline/waking
  // (credential/live-only routes still attempt backend directly when base exists)
  const requiresBackend =
    path.includes('/credentials') ||
    path.includes('/evaluations/judge') ||
    path.includes('/prompts/optimize/live') ||
    path.includes('/playground/execute/stream');

  if (!base || (!requiresBackend && statusSnapshot.state !== 'connected')) {
    return dispatchStandalone<T>(path, options);
  }

  const url = `${base}${path}`;
  const headers = new Headers(options.headers || {});
  headers.set('X-Session-Id', getSessionId());
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), requiresBackend ? 45000 : 12000);
    const res = await fetch(url, { ...options, headers, signal: controller.signal });
    clearTimeout(timer);
    const contentType = res.headers.get('content-type') || '';
    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      if (contentType.includes('application/json')) {
        try {
          const body = await res.json();
          detail = body.detail || detail;
        } catch {
          // ignore
        }
      }
      throw new ApiError(res.status, detail);
    }
    if (!contentType.includes('application/json')) {
      throw new ApiError(502, `Expected JSON from ${path} but received ${contentType || 'unknown'}.`);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (!(err instanceof ApiError) && !requiresBackend) {
      return dispatchStandalone<T>(path, options);
    }
    throw err;
  }
}

export async function apiDownloadBlob(path: string): Promise<Blob> {
  const base = getConfiguredBackendUrl();
  if (!base || statusSnapshot.state !== 'connected') {
    return exportStandaloneBlob(path);
  }
  const res = await fetch(`${base}${path}`, { headers: { 'X-Session-Id': getSessionId() } });
  if (!res.ok) throw new ApiError(res.status, `Export failed (${res.status})`);
  return res.blob();
}
