import { dispatchStandalone, exportStandaloneBlob } from '../standalone/client';

const SESSION_STORAGE_KEY = 'promptlab_session_id';
const BACKEND_URL_STORAGE_KEY = 'promptlab_custom_backend_url';

export type RuntimeMode = 'standalone' | 'remote_backend' | 'local_backend';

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

export function getConfiguredBackendUrl(): string {
  try {
    const custom = localStorage.getItem(BACKEND_URL_STORAGE_KEY);
    if (custom && custom.trim()) return custom.trim().replace(/\/$/, '');
  } catch {
    // ignore storage errors
  }
  const envUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  return envUrl ? envUrl.trim().replace(/\/$/, '') : '';
}

export function setConfiguredBackendUrl(url: string): void {
  try {
    const cleaned = url.trim().replace(/\/$/, '');
    if (!cleaned) localStorage.removeItem(BACKEND_URL_STORAGE_KEY);
    else localStorage.setItem(BACKEND_URL_STORAGE_KEY, cleaned);
  } catch {
    // ignore
  }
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

export async function verifyBackendHealth(baseUrl: string): Promise<{ healthy: boolean; message: string }> {
  const cleaned = baseUrl.trim().replace(/\/$/, '');
  if (!cleaned) return { healthy: false, message: 'No backend URL configured (Standalone Browser Mode active).' };
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    const res = await fetch(`${cleaned}/api/v1/health`, { signal: controller.signal });
    clearTimeout(timer);
    const ct = res.headers.get('content-type') || '';
    if (!res.ok) return { healthy: false, message: `HTTP ${res.status} from backend health endpoint.` };
    if (!ct.includes('application/json')) {
      return { healthy: false, message: `Expected JSON health response, got '${ct || 'unknown'}' (HTML fallback rejected).` };
    }
    const body = (await res.json()) as { status?: string; version?: string };
    if (body.status !== 'ok') {
      return { healthy: false, message: 'Unexpected health schema: missing status="ok".' };
    }
    return { healthy: true, message: `Connected to FastAPI backend v${body.version || '1.0'}.` };
  } catch (err) {
    return { healthy: false, message: err instanceof Error ? err.message : 'Backend unreachable or CORS blocked.' };
  }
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
  if (!base) {
    return dispatchStandalone<T>(path, options);
  }

  const url = `${base}${path}`;
  const headers = new Headers(options.headers || {});
  headers.set('X-Session-Id', getSessionId());
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  try {
    const res = await fetch(url, { ...options, headers });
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
    if (!(err instanceof ApiError) && !path.includes('/credentials')) {
      return dispatchStandalone<T>(path, options);
    }
    throw err;
  }
}

export async function apiDownloadBlob(path: string): Promise<Blob> {
  const base = getConfiguredBackendUrl();
  if (!base) {
    return exportStandaloneBlob(path);
  }
  const res = await fetch(`${base}${path}`, { headers: { 'X-Session-Id': getSessionId() } });
  if (!res.ok) throw new ApiError(res.status, `Export failed (${res.status})`);
  return res.blob();
}
