// The local server's JSON API (src/masterz/server.py).

export type Crate = { name: string; parts: string[]; count: number };

export type Settings = {
  target_lufs: number;
  tolerance_lu: number;
  turn_down: boolean;
  limit_budget_db: number;
  punch_floor_db: number;
  ceiling_dbtp: number;
};

export type State = { serato_running: boolean; settings: Settings; backup_dir: string };

export type MasterzInfo = { mode: string; gain: number; limit: number; lufs_before: number; lufs_after: number; date: string };

export type Track = {
  path: string;
  name: string;
  format: string;
  exists: boolean;
  measured: boolean;
  masterz: MasterzInfo | null;
  has_backup: boolean;
  left_alone: string | null; // checked by Masterz and deliberately not changed: why
  quality?: string;
  bitrate_kbps?: number | null;
  lufs?: number;
  true_peak?: number;
  plr?: number;
  cutoff_khz?: number;
  verdict?: 'in-range' | 'bring-up' | 'turn-down' | 'loud';
  gain_db?: number;
  flags?: string[];
  redownload?: boolean;
};

export type Job = {
  id: string;
  kind: 'analyse' | 'master' | 'undo';
  total: number;
  done: number;
  current: string | null;
  results: { path: string | null; ok: boolean; message: string }[];
  running: boolean;
};

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => null);
    throw new Error(detail?.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

export const api = {
  state: () => call<State>('GET', '/api/state'),
  crates: () => call<Crate[]>('GET', '/api/crates'),
  tracks: (crate: string) => call<Track[]>('GET', `/api/tracks?crate=${encodeURIComponent(crate)}`),
  job: () => call<Job | null>('GET', '/api/job'),
  analyse: (paths: string[]) => call<Job>('POST', '/api/analyse', { paths }),
  master: (paths: string[]) => call<Job>('POST', '/api/master', { paths }),
  undo: (paths: string[]) => call<Job>('POST', '/api/undo', { paths }),
  saveSettings: (s: Pick<Settings, 'target_lufs' | 'turn_down' | 'limit_budget_db' | 'punch_floor_db'>) =>
    call<Settings>('PUT', '/api/settings', s),
};

/** What the app shows and offers for a track. */
export type Status = 'missing' | 'unmeasured' | 'mastered' | 'redownload' | 'todo' | 'fine';

export function statusOf(t: Track): Status {
  if (!t.exists) return 'missing';
  if (t.masterz || t.left_alone) return 'mastered';
  if (!t.measured) return 'unmeasured';
  if (t.redownload) return 'redownload';
  if (t.verdict === 'bring-up' || t.verdict === 'turn-down') return 'todo';
  return 'fine';
}

export const MASTERABLE = ['mp3', 'wav', 'aif', 'aiff'];
