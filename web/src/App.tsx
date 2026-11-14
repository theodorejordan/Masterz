// The app: crate tree on the left, the chosen crate's tracks on the right, the running job at the bottom.
import { useEffect, useMemo, useState } from 'preact/hooks';
import type { Crate, Job, State, Track } from './api.ts';
import { api, MASTERABLE, statusOf } from './api.ts';
import type { CrateOrder } from './CrateTree.tsx';
import { CrateTree } from './CrateTree.tsx';
import { Guide } from './Guide.tsx';
import { Tracks } from './Tracks.tsx';

type Filter = 'all' | 'ready' | 'todo' | 'mastered' | 'redownload';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'ready', label: 'Ready' }, // good to go: mastered, left as is, or already in range
  { key: 'todo', label: 'To do' },
  { key: 'mastered', label: 'Mastered' },
  { key: 'redownload', label: 'Re-download' },
];

const canMaster = (t: Track) => statusOf(t) === 'todo' && MASTERABLE.includes(t.format);
const canUndo = (t: Track) => (statusOf(t) === 'mastered' && t.has_backup) || t.replaced; // one step back each time

export function App() {
  const [state, setState] = useState<State | null>(null);
  const [crates, setCrates] = useState<Crate[]>([]);
  const [crate, setCrate] = useState<string | null>(null);
  const [tracks, setTracks] = useState<Track[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<Filter>('all');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  // One side panel at a time: the guide or the settings. ?guide in the URL opens the guide (handy for a link).
  const [panel, setPanel] = useState<'guide' | 'settings' | null>(location.search.includes('guide') ? 'guide' : null);
  const togglePanel = (p: 'guide' | 'settings') => setPanel(panel === p ? null : p);

  // Crate tree order: A–Z or most recently changed first. Remembered in this browser.
  const [order, setOrder] = useState<CrateOrder>(() => {
    try {
      return localStorage.getItem('masterz.order') === 'recent' ? 'recent' : 'name';
    } catch {
      return 'name';
    }
  });
  const changeOrder = (o: CrateOrder) => {
    setOrder(o);
    try {
      localStorage.setItem('masterz.order', o);
    } catch {
      /* private window: not remembered */
    }
  };

  const refreshTracks = (name = crate) => name && api.tracks(name).then(setTracks).catch((e) => setError(e.message));

  useEffect(() => {
    api.crates().then(setCrates).catch((e) => setError(e.message));
    if (location.hash.length > 1) open(decodeURIComponent(location.hash.slice(1))); // a reload keeps the crate
    api.job().then(setJob);
    const poll = () => api.state().then(setState).catch(() => setState(null));
    poll();
    const id = setInterval(poll, 3000);
    return () => clearInterval(id);
  }, []);

  // While a job runs, follow it; when it ends, reload the tracks.
  useEffect(() => {
    if (!job?.running) return;
    const id = setInterval(async () => {
      const next = await api.job();
      setJob(next);
      if (next && !next.running) refreshTracks();
    }, 1000);
    return () => clearInterval(id);
  }, [job?.id, job?.running]);

  const run = (p: Promise<Job>) => p.then(setJob).catch((e) => setError(e.message));

  const home = () => {
    if (locked) return;
    setCrate(null);
    setTracks([]);
    setSelected(new Set());
    history.replaceState(null, '', location.pathname);
  };

  const open = async (name: string) => {
    if (locked) return;
    setCrate(name);
    setSelected(new Set());
    setError(null);
    const list = await api.tracks(name);
    setTracks(list);
    history.replaceState(null, '', `#${encodeURIComponent(name)}`);
    const unmeasured = list.filter((t) => t.exists && !t.measured).map((t) => t.path);
    if (unmeasured.length && !job?.running) run(api.analyse(unmeasured));
  };

  const shown = useMemo(
    () =>
      tracks.filter((t) => {
        const s = statusOf(t);
        if (filter === 'ready') return s === 'mastered' || s === 'fine';
        if (filter === 'todo') return s === 'todo';
        if (filter === 'mastered') return s === 'mastered';
        if (filter === 'redownload') return s === 'redownload';
        return true;
      }),
    [tracks, filter],
  );

  const counts = useMemo(() => {
    const c = { ready: 0, todo: 0, mastered: 0, redownload: 0 };
    for (const t of tracks) {
      const s = statusOf(t);
      if (s in c) c[s as keyof typeof c]++;
      if (s === 'mastered' || s === 'fine') c.ready++;
    }
    return c;
  }, [tracks]);

  const chosen = tracks.filter((t) => selected.has(t.path));
  const toMaster = chosen.filter(canMaster);
  const toUndo = chosen.filter(canUndo);
  const busy = !!job?.running;
  const locked = busy && job?.kind !== 'analyse'; // mastering or restoring: stay on this crate until it's done
  const seratoOpen = !!state?.serato_running;

  const toggle = (path: string) => {
    const next = new Set(selected);
    next.has(path) ? next.delete(path) : next.add(path);
    setSelected(next);
  };

  return (
    <div class="app">
      <header class="topbar">
        <button class="wordmark" onClick={home} disabled={locked} title="Back to the start">
          masterz
        </button>
        <span class={seratoOpen ? 'serato serato-open' : 'serato'}>
          <span class="dot" aria-hidden="true" />
          {seratoOpen ? 'serato is open: close it to master' : 'serato closed'}
        </span>
        <button class="btn btn-small" aria-pressed={panel === 'guide'} onClick={() => togglePanel('guide')}>
          how to read
        </button>
        {state && (
          <button class="btn btn-small" aria-pressed={panel === 'settings'} onClick={() => togglePanel('settings')}>
            target
          </button>
        )}
      </header>

      <div class="body">
        <nav class="sidebar" aria-label="Crates" aria-disabled={locked} title={locked ? 'Wait for the job to finish' : undefined}>
          <div class="seg seg-small tree-order" role="group" aria-label="Sort crates">
            <button aria-pressed={order === 'name'} onClick={() => changeOrder('name')}>
              A–Z
            </button>
            <button aria-pressed={order === 'recent'} onClick={() => changeOrder('recent')} title="Most recently changed in Serato first">
              recent
            </button>
          </div>
          <CrateTree crates={crates} selected={crate} order={order} onSelect={open} />
        </nav>

        <main class="main">
          <div class="main-inner">
          {busy && job && job.kind !== 'analyse' && (
            <div class="mask" role="status">
              <div class="mask-card">
                <p class="mask-title">{JOB_VERBS[job.kind].toLowerCase()}…</p>
                <div class="mask-progress" aria-hidden="true">
                  <div style={{ width: `${percent(job)}%` }} />
                </div>
                <p class="mask-percent">{percent(job)}%</p>
                <p class="caption">
                  {job.done}/{job.total} done{job.current ? ` · ${job.current}` : ''}
                </p>
                <p class="caption">The list updates when it's finished. Keep Serato closed until then.</p>
              </div>
            </div>
          )}
          {!crate ? (
            <div class="welcome">
              <p class="welcome-title">Pick a crate</p>
              <p class="caption">A parent crate shows every track of its subcrates too.</p>
            </div>
          ) : (
            <>
              <div class="crate-head">
                <h1>{crate.split('%%').join(' / ')}</h1>
                <p class="caption">
                  {tracks.length} tracks · {counts.todo} to do · {counts.mastered} mastered · {counts.redownload} to re-download
                </p>
              </div>
              <div class="toolbar">
                <div class="seg" role="group" aria-label="Show">
                  {FILTERS.map((f) => (
                    <button key={f.key} aria-pressed={filter === f.key} onClick={() => setFilter(f.key)}>
                      {f.label} ({f.key === 'all' ? tracks.length : counts[f.key]})
                    </button>
                  ))}
                </div>
                <button class="btn-link" onClick={() => setSelected(new Set(shown.map((t) => t.path)))}>
                  Select all
                </button>
                <button class="btn-link" disabled={selected.size === 0} onClick={() => setSelected(new Set())}>
                  Clear
                </button>
                <span class="spacer" />
                <button class="btn" disabled={busy || seratoOpen || toUndo.length === 0} onClick={() => run(api.undo(toUndo.map((t) => t.path)))}>
                  Undo {toUndo.length || ''}
                </button>
                <button
                  class="btn btn-ink"
                  disabled={busy || seratoOpen || toMaster.length === 0}
                  onClick={() => run(api.master(toMaster.map((t) => t.path)))}
                >
                  Master {toMaster.length || ''}
                </button>
              </div>
              {error && <p class="error">{error}</p>}
              {state && <Tracks
                  tracks={shown}
                  settings={state.settings}
                  selected={selected}
                  onToggle={toggle}
                  onToggleAll={(all) => setSelected(new Set(all ? shown.map((t) => t.path) : []))}
                  canWrite={!busy && !seratoOpen}
                  why={seratoOpen ? 'Serato is open: close it first' : 'Wait for the job to finish'}
                  onReplace={(path, id) => run(api.replace(path, id))}
                  onOpenCrate={open}
                />}
            </>
          )}
          </div>
        </main>
      </div>

      {panel === 'guide' && state && <Guide settings={state.settings} onClose={() => setPanel(null)} />}
      {panel === 'settings' && state && (
        <SettingsPanel
          state={state}
          onClose={() => setPanel(null)}
          onSaved={(s) => {
            setState(s);
            refreshTracks();
          }}
        />
      )}
      {job && !(job.running && job.kind !== 'analyse') && <JobBar job={job} onClose={() => setJob(null)} />}
    </div>
  );
}

const percent = (job: Job) => (job.total ? Math.round((job.done / job.total) * 100) : 0);

const JOB_VERBS = { analyse: 'Analysing', master: 'Mastering', undo: 'Restoring', replace: 'Replacing' };
const JOB_DONE = { analyse: 'Analysed', master: 'Mastered', undo: 'Restored', replace: 'Replaced' };

function JobBar(props: { job: Job; onClose: () => void }) {
  const { job } = props;
  const failed = job.results.filter((r) => !r.ok);
  const [open, setOpen] = useState(false);
  return (
    <footer class="jobbar">
      <div class="progress" style={{ width: `${job.total ? (job.done / job.total) * 100 : 100}%` }} />
      <div class="jobbar-row">
        {job.running ? (
          <span>
            {JOB_VERBS[job.kind]} {Math.min(job.total, job.done + (job.kind === 'analyse' ? 0 : 1))}/{job.total}
            {job.current && <span class="muted"> · {job.current}</span>}
          </span>
        ) : (
          <span>
            {JOB_DONE[job.kind]}{' '}
            {job.total - failed.length}/{job.total}
            {failed.length > 0 && <span class="danger"> · {failed.length} not done</span>}
          </span>
        )}
        <span class="spacer" />
        {failed.length > 0 && (
          <button class="btn-link" onClick={() => setOpen(!open)}>
            {open ? 'Hide' : 'Why'}
          </button>
        )}
        {!job.running && (
          <button class="btn-link" onClick={props.onClose}>
            Close
          </button>
        )}
      </div>
      {open && (
        <ul class="failures">
          {failed.map((r, i) => (
            <li key={i}>
              <strong>{r.path ? r.path.split('/').pop() : 'Error'}</strong> {r.message}
            </li>
          ))}
        </ul>
      )}
    </footer>
  );
}

function SettingsPanel(props: { state: State; onSaved: (s: State) => void; onClose: () => void }) {
  const s = props.state.settings;
  const [target, setTarget] = useState(s.target_lufs);
  const [turnDown, setTurnDown] = useState(s.turn_down);
  const [budget, setBudget] = useState(s.limit_budget_db);
  const [floor, setFloor] = useState(s.punch_floor_db);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    try {
      const settings = await api.saveSettings({ target_lufs: target, turn_down: turnDown, limit_budget_db: budget, punch_floor_db: floor });
      props.onSaved({ ...props.state, settings });
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <aside class="guide settings" aria-label="Target and settings">
      <div class="guide-head">
        <h2>target</h2>
        <button class="btn-link" onClick={props.onClose}>
          Close
        </button>
      </div>
      <label>
        Target loudness
        <span class="field">
          <input class="text-input" type="number" step="0.5" value={target} onInput={(e) => setTarget(+e.currentTarget.value)} /> LUFS
        </span>
      </label>
      <label>
        Most limiting when bringing a track up
        <span class="field">
          <input class="text-input" type="number" step="0.5" min="0" max="8" value={budget} onInput={(e) => setBudget(+e.currentTarget.value)} /> dB
        </span>
      </label>
      <label>
        Punch to keep when bringing up
        <span class="field">
          <input class="text-input" type="number" step="0.5" min="6" max="16" value={floor} onInput={(e) => setFloor(+e.currentTarget.value)} /> dB
          <span class="muted">(up to {(s.ceiling_dbtp - floor).toFixed(1)} LUFS)</span>
        </span>
      </label>
      <label class="check">
        <input type="checkbox" checked={turnDown} onChange={(e) => setTurnDown(e.currentTarget.checked)} />
        Turn louder tracks down to the target (lossless for MP3)
      </label>
      <button class="btn" onClick={save}>
        Save
      </button>
      {error && <p class="error">{error}</p>}
      <p class="caption">Backups: {props.state.backup_dir}</p>
    </aside>
  );
}
