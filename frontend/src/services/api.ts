const SESSION_STORAGE_KEY = 'promptlab_session_id';

export function getSessionId(): string {
  try {
    let existing = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!existing || existing.length < 8) {
      const rand =
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `sess-${Math.random().toString(36).slice(2)}-${Date.now()}`;
      existing = rand;
      localStorage.setItem(SESSION_STORAGE_KEY, existing);
    }
    return existing;
  } catch {
    return 'fallback-session-id';
  }
}

export function getApiBase(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  return configured ? configured.replace(/\/$/, '') : '';
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const url = `${getApiBase()}${path}`;
  const headers = new Headers(options.headers || {});
  headers.set('X-Session-Id', getSessionId());
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(url, { ...options, headers });
  const contentType = res.headers.get('content-type') || '';

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    if (contentType.includes('application/json')) {
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch {
        // ignore parse error
      }
    }
    throw new ApiError(res.status, detail);
  }

  if (!contentType.includes('application/json')) {
    throw new ApiError(
      502,
      `Expected JSON from API ${path} but received ${contentType || 'unknown content-type'}. Verify backend connectivity.`
    );
  }

  return res.json() as Promise<T>;
}
