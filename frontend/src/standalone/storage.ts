/**
 * Lightweight browser persistence backed by IndexedDB with automatic localStorage fallback
 * (supports jsdom unit tests and restricted private-browsing contexts).
 * NEVER stores provider API keys by default.
 */

const DB_NAME = 'promptlab_ai_standalone';
const DB_VERSION = 1;
const STORE_NAME = 'kv';
const LS_PREFIX = 'promptlab_kv_';

let dbPromise: Promise<IDBDatabase> | null = null;

function openDb(): Promise<IDBDatabase> | null {
  if (typeof indexedDB === 'undefined') return null;
  if (!dbPromise) {
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  return dbPromise;
}

export async function kvGet<T>(key: string, fallback: T): Promise<T> {
  try {
    const dbp = openDb();
    if (dbp) {
      const db = await dbp;
      return await new Promise<T>((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const req = tx.objectStore(STORE_NAME).get(key);
        req.onsuccess = () => resolve((req.result as T) ?? fallback);
        req.onerror = () => resolve(fallback);
      });
    }
  } catch {
    // fall through to localStorage
  }
  try {
    const raw = localStorage.getItem(LS_PREFIX + key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export async function kvSet<T>(key: string, value: T): Promise<void> {
  try {
    const dbp = openDb();
    if (dbp) {
      const db = await dbp;
      await new Promise<void>((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).put(value, key);
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
      return;
    }
  } catch {
    // fall through to localStorage
  }
  try {
    localStorage.setItem(LS_PREFIX + key, JSON.stringify(value));
  } catch {
    // quota exceeded or unavailable
  }
}

export async function kvClearAll(): Promise<void> {
  try {
    const dbp = openDb();
    if (dbp) {
      const db = await dbp;
      await new Promise<void>((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).clear();
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
    }
  } catch {
    // ignore
  }
  try {
    const keys = Object.keys(localStorage).filter((k) => k.startsWith(LS_PREFIX));
    for (const k of keys) localStorage.removeItem(k);
  } catch {
    // ignore
  }
}

export async function exportAllLocalData(): Promise<Record<string, unknown>> {
  const keys = ['datasets', 'prompts', 'experiments', 'evaluations', 'traces', 'reliability', 'routing', 'baselines'];
  const out: Record<string, unknown> = { exported_at: new Date().toISOString(), runtime: 'browser_standalone' };
  for (const k of keys) {
    out[k] = await kvGet(k, []);
  }
  return out;
}
