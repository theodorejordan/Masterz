// The local server's JSON API (src/masterz/server.py).

export type Crate = { name: string; parts: string[]; count: number; modified: number; subtitle: string }; // modified: Unix time; subtitle: Masterz's own

export type Settings = {
  target_lufs: number;
  tolerance_lu: number;
  turn_down: boolean;
  limit_budget_db: number;
  punch_floor_db: number;
  ceiling_dbtp: number;
  min_bitrate_kbps: number; // a lossy file below it is flagged for re-download; LOSSLESS_ONLY (10000): every lossy file is
  target_format: AddFormat; // what a lossless download becomes when added
  parallel_tracks: number; // tracks mastered at once (1 to 4; the demo is always 1)
  rename_added: boolean; // Add names the file Artist - Title (capitals) from its tags
  rename_format: string; // 'artist-title' for now
};

/** The minimum quality that lets only lossless files pass (server: classify.LOSSLESS_ONLY_KBPS). */
export const LOSSLESS_ONLY = 10000;

export type State = {
  serato_running: boolean;
  // Serato was just closed: the library is read again (the app stays blocked meanwhile); null otherwise
  serato_reading: { step: 'finding' | 'measuring'; done: number; total: number } | null;
  serato_dir: string | null; // the connected library; null until one is connected
  settings: Settings;
  defaults: Settings; // the recommended values
  backup_dir: string;
  crates_version: string;
  demo: boolean; // the hosted demo: a demo library, one copy per visitor, nothing of the visitor's disk
};

/** A demo track and where it comes from (the about tab credits each one). */
export type Credit = {
  file: string;
  artist: string;
  title: string;
  release: string | null;
  label: string | null;
  year: number | null;
  licence: string;
  licence_url: string | null;
  source_page: string | null;
};
export type Demo = { credits: Credit[]; reset_after_min: number };

/** A `_Serato_` folder and what it holds. */
export type Library = { path: string; display: string; where: string; crates: number; tracks: number; empty: boolean };
export type Folder = { path: string; display: string; default: boolean; exists: boolean };
export type Folders = { serato: Library | null; add: Folder | null; downloads: Folder; soulseek: Folder | null; soulseek_usual: Folder; backup: Folder }; // soulseek null: off
export type FolderKey = 'serato' | 'add' | 'downloads' | 'soulseek';
export type Scan = { libraries: Library[]; looked: string[] };
/** What the Mac's folder dialog gave back; for the Serato library, what the folder holds or why it won't do. */
export type FolderPick = { cancelled: boolean; path?: string; display?: string; library?: Library; error?: string };

export type MasterzInfo = { mode: string; gain: number; limit: number; lufs_before: number; lufs_after: number; date: string;
  source?: string }; // mastered anyway from a poorer file ("MP3 128k"), re-encoded at 320k since

export type Track = {
  path: string;
  name: string;
  format: string;
  exists: boolean;
  position: number | null; // its place in the crate, Serato's "#"; none while it waits to go in
  crates: string[]; // every crate it's in, full names ("2027%%main")
  measured: boolean;
  masterz: MasterzInfo | null;
  stale: boolean; // mastered with settings that are no longer the current ones (made again from its original by Master)
  has_backup: boolean;
  replaced: boolean; // its audio was replaced by a better copy (the old file is kept)
  left_alone: string | null; // checked by Masterz and deliberately not changed: why
  waiting_for: string[]; // added in the app, goes into these crates once Serato is closed
  becomes: AddFormat | null; // still to be converted: Master does it, and it stays out of Serato until then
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
  kind: 'analyse' | 'master' | 'undo' | 'replace' | 'add';
  total: number;
  done: number;
  current: string | null;
  results: { path: string | null; ok: boolean; message: string }[];
  running: boolean;
  paths?: string[]; // the tracks the job was given (mastering, restoring, replacing)
  active?: string[]; // the ones being worked on now
  progress?: Record<string, [string, number]>; // mastering: each active track's step and fraction done
  crate?: string | null; // the crate it was started from
  queue?: Job[]; // /api/job: the jobs waiting their turn, in order
  finished?: Job[]; // /api/job: the last jobs that ended
};

/** The shared analysis queue: every crate opened and "analyse all" add to it; all of them move forward together. */
export type Analysis = {
  running: boolean;
  run: number;
  done: number;
  total: number;
  crates: Record<string, [number, number]>; // crates opened, or all after "analyse all" (subcrates included): [done, total]
  current: string[]; // paths being measured
  errors: string[]; // failures of the running run, or of the last one
  unqueued: number; // tracks of the crates neither measured nor asked for
  library: number; // tracks of the crates that exist on disk
  measured: number; // of those, already measured
};

/**
 * What the start page and the sidebar show. One state, read by both, so they never disagree.
 * loading: nothing known yet (no flash of another state) · unconnected: no Serato library connected yet (the welcome
 * screen: purpose, then finding the library) · empty: connected, no crate · fresh: nothing measured ·
 * partial: some measured · ready: every track measured.
 */
export type LibraryState = 'loading' | 'unconnected' | 'empty' | 'fresh' | 'partial' | 'ready';

export function libraryState(crates: Crate[] | null, analysis: Analysis | null, state: State | null): LibraryState {
  if (!crates || !analysis || !state) return 'loading';
  if (!state.serato_dir) return 'unconnected';
  if (crates.length === 0) return 'empty';
  if (analysis.measured === 0) return 'fresh';
  return analysis.measured < analysis.library ? 'partial' : 'ready';
}

/** A dropped file checked against the track it would replace. Nothing written yet. */
export type ReplaceCheck = {
  ok: boolean;
  problem: string | null;
  id: string | null; // to apply it
  lag_ms: number;
  lossless: boolean; // the new MP3 kept as it is, no re-encode
  speed_ratio: number; // the new copy stretched by this much to run exactly like the old one (1: as it is)
  timing: 'shift' | 'speed' | 'holes' | '';
  holes: { at_s: number; ms: number }[]; // ms > 0: missing in the new copy; < 0: extra in it
  start_s: number; // how much later the new copy starts (< 0: earlier)
  needs_ok: boolean; // a repair the owner accepts first
  similarity: number;
  old_duration_s: number;
  new_duration_s: number;
  quality: string;
  flags: string[];
  redownload: boolean;
  verdict: 'in-range' | 'bring-up' | 'turn-down' | 'loud' | '';
  gain_db: number;
  new: { lufs: number; cutoff_khz: number };
};

/** What a lossless download becomes (a lossy one is always MP3). */
export type AddFormat = 'mp3' | 'aiff' | 'wav';
export const FORMAT_NAME: Record<AddFormat, string> = { mp3: 'MP3 320k', aiff: 'AIFF', wav: 'WAV' };

/** A picked file checked before it's added to a crate. Nothing written yet. */
export type AddCheck = {
  ok: boolean;
  problem: string | null;
  id: string | null; // to add it
  filename: string;
  name: string; // the name it gets in the folder
  quality: string;
  flags: string[];
  redownload: boolean;
  duplicate: string | null; // a track of the library with the same name
  converted: boolean; // becomes another format when it's mastered
  lufs: number;
  duration_s: number;
  cutoff_khz: number;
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
  demo: () => call<Demo>('GET', '/api/demo'),
  crates: () => call<Crate[]>('GET', '/api/crates'),
  subtitle: (crate: string, subtitle: string) => call<{ subtitle: string }>('PUT', '/api/crates/subtitle', { crate, subtitle }),
  folders: () => call<Folders>('GET', '/api/folders'),
  scanFolders: () => call<Scan>('POST', '/api/folders/scan'),
  pickFolder: (kind: FolderKey) => call<FolderPick>('POST', `/api/folders/pick?kind=${kind}`),
  saveFolders: (changes: Partial<Record<FolderKey, string | null>>) => call<Folders>('PUT', '/api/folders', changes),
  tracks: (crate: string) => call<Track[]>('GET', `/api/tracks?crate=${encodeURIComponent(crate)}`),
  job: () => call<Job | null>('GET', '/api/job'),
  analysis: () => call<Analysis>('GET', '/api/analysis'),
  analyse: (paths: string[], crate: string) => call<Analysis>('POST', '/api/analyse', { paths, crate }),
  analyseLibrary: () => call<Analysis>('POST', '/api/analyse/library'),
  master: (paths: string[], crate?: string | null) => call<Job>('POST', '/api/master', { paths, crate }),
  undo: (paths: string[], crate?: string | null) => call<Job>('POST', '/api/undo', { paths, crate }),
  dropJob: (id: string) => call<Job | null>('DELETE', `/api/job/${id}`),
  checkReplace: async (path: string, file: File): Promise<ReplaceCheck> => {
    const res = await fetch(`/api/replace/check?path=${encodeURIComponent(path)}`, {
      method: 'POST',
      headers: { 'X-Filename': encodeURIComponent(file.name) },
      body: file,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? `${res.status} ${res.statusText}`);
    return res.json();
  },
  checkAdd: async (crate: string, file: File, format: AddFormat): Promise<AddCheck> => {
    const res = await fetch(`/api/add/check?crate=${encodeURIComponent(crate)}&format=${format}`, {
      method: 'POST',
      headers: { 'X-Filename': encodeURIComponent(file.name) },
      body: file,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? `${res.status} ${res.statusText}`);
    return res.json();
  },
  pickAdd: (crate: string) => call<{ paths: string[] }>('POST', `/api/add/pick?crate=${encodeURIComponent(crate)}`),
  checkAddPath: (crate: string, path: string, format: AddFormat) =>
    call<AddCheck>('POST', `/api/add/check_path?crate=${encodeURIComponent(crate)}&path=${encodeURIComponent(path)}&format=${format}`),
  add: (crate: string, items: { id: string; filename: string }[], format: AddFormat) =>
    call<Job>('POST', '/api/add', { crate, items, format }),
  keepFormat: (paths: string[]) => call<{ kept: string[] }>('POST', '/api/add/keep', { paths }),
  replace: (path: string, id: string, filename?: string, repair = false, crate?: string | null) =>
    call<Job>('POST', '/api/replace', { path, id, filename, repair, crate }),
  saveSettings: (s: Pick<Settings, 'target_lufs' | 'turn_down' | 'limit_budget_db' | 'punch_floor_db'> & Partial<Pick<Settings, 'min_bitrate_kbps' | 'target_format' | 'rename_added' | 'rename_format' | 'parallel_tracks'>>) =>
    call<Settings>('PUT', '/api/settings', s),
};

/** What the app shows and offers for a track. */
export type Status = 'missing' | 'unmeasured' | 'mastered' | 'stale' | 'redownload' | 'todo' | 'fine';

/** Masterz can master it: to do, or mastered with other settings and the original is still there to start from. */
export const canMaster = (t: Track) =>
  (!!t.becomes || MASTERABLE.includes(t.format)) && (statusOf(t) === 'todo' || (statusOf(t) === 'stale' && t.has_backup));

/** Counts as work to do: to do, or to make again. */
export const isTodo = (t: Track) => statusOf(t) === 'todo' || statusOf(t) === 'stale';

/** Undo goes one step back each time: a mastering, then a replacement. */
export const canUndo = (t: Track) => ((statusOf(t) === 'mastered' || statusOf(t) === 'stale') && t.has_backup) || !!t.replaced;

/** What Undo takes back next, said on the button (owner, 2026-12-23). */
export const undoLabel = (t: Track) => (t.masterz ? 'Undo mastering' : 'Undo replace');

export function statusOf(t: Track): Status {
  if (!t.exists) return 'missing';
  if (t.masterz && t.stale) return 'stale';
  if (t.masterz || t.left_alone) return 'mastered';
  if (!t.measured) return 'unmeasured';
  if (t.becomes) return 'todo'; // to convert, whether its loudness needs anything or not
  if (t.redownload) return 'redownload';
  if (t.verdict === 'bring-up' || t.verdict === 'turn-down') return 'todo';
  return 'fine';
}

export const MASTERABLE = ['mp3', 'wav', 'aif', 'aiff'];
export const REPLACEABLE = ['mp3']; // WAV/AIFF next
