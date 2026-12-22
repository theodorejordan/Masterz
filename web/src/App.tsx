// The app: crate tree on the left, the chosen crate's tracks on the right, the running job at the bottom.
import { Button, Notifications, notify, Progress, SegmentedControl, Veil } from '@beastui/preact';
import { useEffect, useMemo, useRef, useState } from 'preact/hooks';
import type { AddFormat, Analysis, Crate, FolderKey, Job, State, Track } from './api.ts';
import { api, canMaster, isTodo, libraryState, statusOf } from './api.ts';
import type { Source } from './Add.tsx';
import { AddPanel } from './Add.tsx';
import type { CrateOrder } from './CrateTree.tsx';
import { CrateTree } from './CrateTree.tsx';
import { Home } from './Home.tsx';
import type { PanelTab } from './Panel.tsx';
import { Subtitle } from './Subtitle.tsx';
import { ThemeSwitch } from './ThemeSwitch.tsx';
import { PANEL_ID, SidePanel } from './Panel.tsx';
import { SeratoGate } from './SeratoGate.tsx';
import { DemoIntro, demoIntroSeen, markDemoIntroSeen, markSeen, newToShow, WhatsNew } from './Tour.tsx';
import { UnavailableButton } from './Unavailable.tsx';
import type { Work } from './Tracks.tsx';
import { Tracks } from './Tracks.tsx';
import { Welcome } from './Welcome.tsx';

type Filter = 'all' | 'ready' | 'todo' | 'mastered' | 'redownload';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'ready', label: 'Ready' }, // good to go: mastered, left as is, or already in range
  { key: 'todo', label: 'To do' },
  { key: 'mastered', label: 'Mastered' },
  { key: 'redownload', label: 'Re-download' },
];


export function App() {
  const [state, setState] = useState<State | null>(null);
  const [crates, setCrates] = useState<Crate[] | null>(null); // null until the first answer
  const [crate, setCrate] = useState<string | null>(null);
  const [tracks, setTracks] = useState<Track[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filter, setFilter] = useState<Filter>('all');
  const [job, setJob] = useState<Job | null>(null);
  const busy = !!job?.running || !!job?.queue?.length; // a job running, or some waiting their turn
  const [error, setError] = useState<string | null>(null);
  // The crate being opened: the current view stays, veiled, until its tracks arrive. Only the last click counts.
  const [opening, setOpening] = useState<string | null>(null);
  const openSeq = useRef(0);
  // The crate on screen, for answers that arrive later (a job's end, an analysis)
  const crateRef = useRef<string | null>(null);
  crateRef.current = crate;
  const [reloading, setReloading] = useState(false); // new figures are on their way
  // Files picked (or dropped) to add to the open crate
  const [adding, setAdding] = useState<Source[] | null>(null);
  const [picking, setPicking] = useState(false); // the Mac's file dialog is open
  const [dropOver, setDropOver] = useState(false);
  // The shared analysis queue (every crate opened, "analyse all"); its failures, once closed, stay hidden
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [closedRun, setClosedRun] = useState(0);
  const checkAnalysis = () => api.analysis().then(setAnalysis).catch(() => {});
  // The side panel: settings, how to read, about. ?guide in the URL opens it on how to read (handy for a link).
  const [panelOpen, setPanelOpen] = useState(location.search.includes('guide'));
  const [panelTab, setPanelTab] = useState<PanelTab>(location.search.includes('guide') ? 'guide' : 'settings');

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

  const refreshTracks = () => {
    const name = crateRef.current;
    if (!name) return Promise.resolve();
    return api
      .tracks(name)
      .then((list) => crateRef.current === name && setTracks(list))
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    api.crates().then(setCrates).catch((e) => setError(e.message));
    if (location.hash.length > 1) open(decodeURIComponent(location.hash.slice(1))); // a reload keeps the crate
    api.job().then((j) => {
      for (const f of j?.finished ?? []) ended.current.add(f.id); // ended before this page: not shown again
      if (j && !j.running) ended.current.add(j.id);
      setJob(j);
    });
    checkAnalysis();
    const poll = () => api.state().then(setState).catch(() => setState(null));
    poll();
    const id = setInterval(poll, 3000);
    return () => clearInterval(id);
  }, []);

  // While Serato blocks the app, its state is asked every second: the dialog follows the reading, then lets go at once
  const gated = !!state?.serato_running || !!state?.serato_reading;
  useEffect(() => {
    if (!gated) return;
    const id = setInterval(() => api.state().then(setState).catch(() => {}), 1000);
    return () => clearInterval(id);
  }, [gated]);
  const libraryRead = () => {
    api.crates().then(setCrates).catch(() => {});
    refreshTracks();
    checkAnalysis();
  };

  // Crates changed in Serato (a track removed, a crate added…) or by Masterz: reload them and the open list.
  // Not while a job runs or a crate opens: the job reloads at its end, opening fetches fresh anyway.
  const seenVersion = useRef<string | null>(null);
  useEffect(() => {
    const v = state?.crates_version;
    if (!v) return;
    if (seenVersion.current && seenVersion.current !== v && !busy && !opening) {
      api.crates().then(setCrates).catch(() => {});
      refreshTracks();
    }
    if (!busy && !opening) seenVersion.current = v;
  }, [state?.crates_version, busy, opening]);

  // While jobs run or wait their turn, follow them; each track's result reloads the list (a track goes from to do to
  // mastered on its own, owner 2026-12-07, not when the whole job ends); each job that ends reloads the tracks and
  // shows its failures. The server keeps the last jobs that ended, so one that ends between two looks isn't missed.
  const seenResults = useRef<{ id: string; n: number }>({ id: '', n: 0 });
  const ended = useRef(new Set<string>());
  useEffect(() => {
    if (!busy) return;
    const id = setInterval(async () => {
      const next = await api.job().catch(() => null);
      if (!next) return;
      setJob(next);
      if (next.running && (next.id !== seenResults.current.id || next.results.length !== seenResults.current.n)) {
        if (next.results.length) refreshTracks();
        seenResults.current = { id: next.id, n: next.results.length };
      }
      const fresh = (next.finished ?? []).filter((f) => !ended.current.has(f.id));
      for (const f of fresh) {
        ended.current.add(f.id);
        notifyFailures(f);
      }
      if (fresh.length) {
        setReloading(true);
        refreshTracks().finally(() => setReloading(false));
        checkAnalysis();
        if (fresh.some((f) => f.kind === 'add')) api.crates().then(setCrates).catch(() => {});
      }
    }, 1000);
    return () => clearInterval(id);
  }, [busy]);

  // While tracks are analysed, follow the queue
  useEffect(() => {
    if (!analysis?.running) return;
    const id = setInterval(checkAnalysis, 1000);
    return () => clearInterval(id);
  }, [analysis?.running, analysis?.run]);

  // A job joins the queue (owner, 2026-12-14): other crates can be mastered or added to meanwhile, it starts when the
  // ones before it end. The server says which crate each job came from.
  const run = (p: Promise<Job>) =>
    p
      .then(() => api.job())
      .then(setJob)
      .catch((e) => setError(e.message));

  const home = () => {
    openSeq.current++;
    setOpening(null);
    setCrate(null);
    setTracks([]);
    setSelected(new Set());
    history.replaceState(null, '', location.pathname);
  };

  const open = async (name: string) => {
    const seq = ++openSeq.current;
    setOpening(name);
    let list: Track[] = [];
    let failed: string | null = null;
    try {
      list = await api.tracks(name);
    } catch (e) {
      failed = (e as Error).message;
    }
    if (seq !== openSeq.current) return; // another crate was clicked meanwhile
    // Tracks never measured join the analysis queue, next to whatever is analysed already
    const unmeasured = list.filter((t) => t.exists && !t.measured).map((t) => t.path);
    const next = await (unmeasured.length ? api.analyse(unmeasured, name) : api.analysis()).catch(() => null);
    if (seq !== openSeq.current) return;
    if (next) setAnalysis(next);
    setOpening(null);
    setCrate(name);
    setTracks(list);
    setSelected(new Set());
    setAdding(null);
    setError(failed);
    history.replaceState(null, '', `#${encodeURIComponent(name)}`);
  };

  const shown = useMemo(
    () =>
      tracks.filter((t) => {
        const s = statusOf(t);
        if (filter === 'ready') return s === 'mastered' || s === 'fine';
        if (filter === 'todo') return isTodo(t);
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
      if (s === 'stale') c.todo++; // mastered with other settings: to be made again
      if (s === 'mastered' || s === 'fine') c.ready++;
    }
    return c;
  }, [tracks]);

  const chosen = tracks.filter((t) => selected.has(t.path));
  // Tracks a job running or waiting will still work on: not asked for twice
  const queued = useMemo(() => {
    const out = new Set<string>();
    const left = (j: Job) => {
      if (j.kind === 'add' || j.kind === 'analyse') return;
      const done = new Set(j.results.map((r) => r.path));
      for (const p of j.paths ?? []) if (!done.has(p)) out.add(p);
    };
    if (job?.running) left(job);
    for (const q of job?.queue ?? []) left(q);
    return out;
  }, [job]);
  const toMaster = chosen.filter((t) => canMaster(t) && !queued.has(t.path));
  // Mastered with other settings, but nothing to start again from (a lossless download added in one pass): say so
  const noOriginal = chosen.filter((t) => statusOf(t) === 'stale' && !t.has_backup);
  // Mastering, restoring, replacing: the rows being worked on say so, the rest of the list stays usable (owner,
  // 2026-12-07: a veil over 20 tracks to master 2 made no sense). Adding neither veils the crate nor shows the bottom
  // bar (owner, 2026-12-14): the line under its crate in the tree says how far, its new rows come in one by one, and
  // its failures come as notifications.
  // Tracks of the jobs waiting their turn read "Waiting" too.
  const work: Work | null = useMemo(() => {
    if (!queued.size) return null;
    const writing = job?.running && job.kind !== 'add' && job.kind !== 'analyse';
    const active = new Set(writing ? job.active ?? [] : []);
    return {
      kind: writing ? (job.kind as Work['kind']) : 'master',
      active,
      waiting: new Set([...queued].filter((p) => !active.has(p))),
      progress: (writing && job.progress) || {},
    };
  }, [job, queued]);
  const jobPct = job?.running && job.crate ? { crate: job.crate, pct: percent(job) } : null;
  // What a lossless download becomes: the quality the user aims for (Settings > Quality)
  const format: AddFormat = state?.settings.target_format ?? 'mp3';
  const seratoOpen = !!state?.serato_running;
  const isDemo = !!state?.demo;

  // A crate's list shows once all its tracks are measured; until then, the veil shows its share of the analysis.
  const pending = tracks.filter((t) => t.exists && !t.measured);
  const crateList = crates ?? [];
  const lib = libraryState(crates, analysis, state);

  // The welcome modals (owner, 2026-12-07): the demo's on a first visit, "What's new" once after an update. Once per page
  // load at most, so a blocked localStorage can't bring one back at every change of state.
  const [tour, setTour] = useState<string | null>(null); // 'demo', or the version whose news is shown
  const toured = useRef(false);
  useEffect(() => {
    if (toured.current || !state) return;
    if (state.demo) {
      toured.current = true;
      if (!demoIntroSeen()) setTour('demo');
    } else if (lib !== 'loading' && lib !== 'unconnected') {
      toured.current = true;
      setTour(newToShow(__MASTERZ_VERSION__));
    }
  }, [state, lib]);
  const closeTour = () => {
    if (tour === 'demo') markDemoIntroSeen();
    else if (tour === __MASTERZ_VERSION__) markSeen(tour); // read again by hand: nothing to remember
    setTour(null);
  };
  // Before a library is connected there is the welcome screen alone: no sidebar, no Serato state
  const bare = lib === 'loading' || lib === 'unconnected';
  // A library connected (or changed, or let go) on the welcome screen or in the settings: everything is read again
  const reloadLibrary = async () => {
    const [st, cr, an] = await Promise.all([api.state(), api.crates(), api.analysis()]);
    setState(st);
    setCrates(cr);
    setAnalysis(an);
  };
  const connect = async (path: string) => {
    await api.saveFolders({ serato: path });
    home();
    await reloadLibrary();
  };
  const foldersChanged = (kind: FolderKey) => {
    if (kind !== 'serato') return;
    home();
    reloadLibrary().catch((e) => setError(e.message));
  };
  const analyseAll = () => api.analyseLibrary().then(setAnalysis).catch((e) => setError(e.message));
  const entry = (crate && analysis?.crates[crate]) || null;
  const crateDone = !!entry && entry[0] >= entry[1];
  const waiting = !!crate && pending.length > 0 && ((!!entry && !crateDone && !!analysis?.running) || reloading);
  // This crate's tracks are all done (or the queue stopped): reload them once
  useEffect(() => {
    if (!crate || pending.length === 0 || !analysis) return;
    if (crateDone || !analysis.running) {
      setReloading(true);
      refreshTracks().finally(() => setReloading(false));
    }
  }, [crate, crateDone, analysis?.running, analysis?.run]);
  const inProgress = analysis?.running ? analysis.crates : null;
  const allPct = analysis && analysis.total ? Math.round((analysis.done / analysis.total) * 100) : 0;
  const measuringHere = analysis ? pending.filter((t) => analysis.current.includes(t.path)).map((t) => t.name) : [];

  const toggle = (path: string) => {
    const next = new Set(selected);
    next.has(path) ? next.delete(path) : next.add(path);
    setSelected(next);
  };

  const here = crates?.find((c) => c.name === crate);
  const saveSubtitle = (name: string, subtitle: string) => {
    // Here at once, so coming back to the crate shows it even before the server answers
    setCrates((list) => list && list.map((c) => (c.name === name ? { ...c, subtitle } : c)));
    api.subtitle(name, subtitle).catch((e) => setError(e.message));
  };

  // What veils the crate: a crate being opened, or its tracks being analysed
  const veil = opening
    ? { title: 'Opening', content: <p>{opening.split('%%').join(' / ')}</p>, delay: true } // a small crate opens in a blink: no flash
    : waiting
      ? {
          title: 'Analysing',
          content: (
            <JobVeil
              pct={entry ? Math.round((entry[0] / Math.max(entry[1], 1)) * 100) : 100}
              lines={[
                `${entry ? `${entry[0]}/${entry[1]}` : `${pending.length}`} done${measuringHere.length ? ` · ${measuringHere[0]}` : ''}`,
                analysis && entry && analysis.total > entry[1]
                  ? 'Other crates are analysed at the same time. Once only per track, then it opens instantly.'
                  : "Tracks measured for the first time: once only, then it's instant.",
              ]}
            />
          ),
          delay: false,
        }
      : null;

  return (
    <div class="app" data-bare={bare || undefined}>
      <header class="mz-top">
        <button type="button" class="mz-word" onClick={home} title="Back to the start">
          masterz
        </button>
        <div class="mz-top-tools">
        {!bare && !isDemo && (
          <span class="mz-dot" data-on={seratoOpen || undefined}>
            {seratoOpen ? 'Serato is open: close it to master' : 'Serato closed'}
          </span>
        )}
        {isDemo && (
          <button type="button" class="b-tag" title="A demo library under free licences. This copy is yours; it's reset after an hour away. Click to read the welcome again." onClick={() => setTour('demo')}>
            Demo · your own copy
          </button>
        )}
        {(!bare || isDemo) && <span class="mz-sep" aria-hidden="true" />}
        <ThemeSwitch />
        {!bare && <span class="mz-sep" aria-hidden="true" />}
        {/* No settings on the welcome screen: nothing to set before a library is connected */}
        {!bare && <Button
          variant="secondary"
          class="mz-settings"
          iconOnly
          aria-label="Settings, how to read, changelog"
          aria-controls={PANEL_ID}
          aria-expanded={panelOpen}
          onClick={() => setPanelOpen(!panelOpen)}
        >
          <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
            <circle cx="16" cy="7" r="2" />
            <circle cx="10" cy="17" r="2" />
          </svg>
        </Button>}
        </div>
      </header>

      {!bare && (
      <nav class="mz-side" aria-label="Crates">
        <div class="mz-section">
          <span>Crates</span>
          {crateList.length > 0 && <span class="mz-count">{crateList.length}</span>}
          <span class="grow" />
          {/* Useless with a single crate */}
          {crateList.length > 1 && (
            <SegmentedControl
              label="Sort crates"
              value={order}
              onChange={changeOrder}
              options={[
                { value: 'name', label: 'A–Z' },
                { value: 'recent', label: 'Recent' },
              ]}
            />
          )}
        </div>
        {lib === 'empty' ? (
          <div class="mz-side-empty">
            <p>No crates yet</p>
            <p class="mz-muted">Crates made in Serato show here as soon as it writes them.</p>
          </div>
        ) : (
          <div class="mz-tree">
            <CrateTree crates={crateList} selected={opening ?? crate} progress={inProgress} job={jobPct} order={order} onSelect={open} />
          </div>
        )}
        {analysis && (analysis.running || analysis.unqueued > 0) && (
          <div class="mz-side-foot">
            {analysis.running && (
              <>
                <div class="row">
                  <span>Analysing</span>
                  <span>
                    {analysis.done.toLocaleString('en')} / {analysis.total.toLocaleString('en')}
                  </span>
                </div>
                <Progress size="thin" value={allPct} aria-label="Tracks analysed" />
              </>
            )}
            {analysis.unqueued > 0 && (
              <Button variant="link"
                title="Measure every track never measured, so every crate opens without waiting"
                onClick={analyseAll}
              >
                Analyse all · {analysis.unqueued.toLocaleString('en')} left
              </Button>
            )}
          </div>
        )}
      </nav>
      )}

        <main
          class={dropOver ? 'main main-drop' : 'main'}
          onDragOver={(e) => {
            if (!crate || isDemo || !e.dataTransfer?.types.includes('Files')) return;
            e.preventDefault();
            setDropOver(true);
          }}
          onDragLeave={(e) => e.currentTarget === e.target && setDropOver(false)}
          onDrop={(e) => {
            if (!crate || isDemo) return;
            e.preventDefault();
            setDropOver(false);
            const files = [...(e.dataTransfer?.files ?? [])];
            if (files.length) setAdding(files);
          }}
        >
          <Veil class="main-inner" busy={!!veil} title={veil?.title ?? ''} content={veil?.content} delay={veil?.delay}>
          {lib === 'unconnected' ? (
            <Welcome onUse={connect} />
          ) : !crate ? (
            <Home
              lib={lib}
              crates={crates ?? []}
              analysis={analysis}
              onOpen={open}
              onAnalyseAll={analyseAll}
              demo={isDemo}
            />
          ) : (
            <>
              <div class="mz-head">
                <h1>{crate.split('%%').join(' / ')}</h1>
                {here && <Subtitle key={here.name} crate={here.name} label={here.parts.join(' / ')} value={here.subtitle} onSave={saveSubtitle} />}
              </div>
              <div class="mz-tools">
                <SegmentedControl
                  label="Show"
                  value={filter}
                  onChange={setFilter}
                  options={FILTERS.map((f) => ({
                    value: f.key,
                    label: (
                      <>
                        {f.label} <span class="mz-count">{f.key === 'all' ? tracks.length : counts[f.key]}</span>
                      </>
                    ),
                  }))}
                />
                <span class="grow" />
                {isDemo ? (
                  <UnavailableButton why="Checks a download and puts it in the crate. It needs a file from your disk: not in the demo, it is in the app you download.">
                    <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M12 5v14M5 12h14" />
                    </svg>
                    Add tracks
                  </UnavailableButton>
                ) : <Button
                  disabled={!!adding || picking}
                  title="Pick downloaded tracks (or drop them on the list): named from their tags, to master when you want"
                  onClick={() => {
                    setPicking(true);
                    api
                      .pickAdd(crate)
                      .then((r) => r.paths.length && setAdding(r.paths))
                      .catch((e) => setError(e.message))
                      .finally(() => setPicking(false));
                  }}
                >
                  <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M12 5v14M5 12h14" />
                  </svg>
                  {picking ? 'Choosing…' : 'Add tracks'}
                </Button>}
                {/* No Undo in the toolbar (owner, 2026-12-07): it's on each row, and in the open row */}
                <Button
                  variant="primary"
                  disabled={seratoOpen || toMaster.length === 0}
                  title={seratoOpen ? 'Serato is open: close it first' : noOriginal.length
                    ? `${noOriginal.length === 1 ? noOriginal[0].name : `${noOriginal.length} tracks`}: can't be made again, no original was kept (added and mastered in one pass)`
                    : undefined}
                  onClick={() => run(api.master(toMaster.map((t) => t.path), crate))}
                >
                  Master{toMaster.length ? ` ${toMaster.length}` : ''}
                </Button>
              </div>
              {error && <p class="b-field__error mz-pad">{error}</p>}
              {adding && (
                <div class="mz-pad">
                <AddPanel
                  crate={crate}
                  files={adding}
                  format={format}
                  seratoOpen={seratoOpen}
                  onAdd={(items) => run(api.add(crate, items, format))}
                  onClose={() => setAdding(null)}
                />
                </div>
              )}
              {state && <Tracks
                  crate={crate}
                  tracks={shown}
                  settings={state.settings}
                  selected={selected}
                  onToggle={toggle}
                  onToggleAll={(all) => setSelected(new Set(all ? shown.map((t) => t.path) : []))}
                  canWrite={!seratoOpen}
                  why="Serato is open: close it first"
                  onReplace={(path, id, filename, repair) => run(api.replace(path, id, filename, repair, crate))}
                  onUndo={(path) => run(api.undo([path], crate))}
                  onMaster={(path) => run(api.master([path], crate))}
                  onKeepFormat={(path) => {
                    setError(null);
                    api.keepFormat([path]).then(refreshTracks).catch((e) => setError(e.message));
                  }}
                  work={work}
                  demo={isDemo}
                  onOpenCrate={open}
                />}
            </>
          )}
          </Veil>
        </main>

      <SidePanel
        open={panelOpen}
        tab={panelTab}
        onTab={setPanelTab}
        onClose={() => setPanelOpen(false)}
        state={state}
        onSaved={(s) => {
          setState(s);
          refreshTracks();
        }}
        onFoldersChanged={foldersChanged}
      />
      <DemoIntro open={tour === 'demo'} onClose={closeTour} />
      {tour && tour !== 'demo' && <WhatsNew version={tour} onClose={closeTour} />}
      {!bare && !isDemo && <SeratoGate state={state} onRead={libraryRead} />}
      <Notifications />
      {/* A job's progress shows here (and on its rows), unless it veils the crate; analysis shows in the veil and the
          crate tree, never here: once done, here only if some tracks failed */}
      {job && job.kind !== 'add' ? (
        <JobBar
          job={job}
          onClose={() => setJob(null)}
          // The demo's machine has 2 GB: one job at a time for every visitor (server.py, demo_slot)
          hint={isDemo ? 'Shared demo: visitors take turns, one job at a time.' : 'Keep Serato closed until it ends.'}
        />
      ) : (
        analysis &&
        !analysis.running &&
        analysis.errors.length > 0 &&
        closedRun !== analysis.run && (
          // Analysis never shows down here, except tracks that couldn't be measured
          <JobBar
            job={{
              id: `analysis-${analysis.run}`,
              kind: 'analyse',
              total: analysis.total,
              done: analysis.total,
              current: null,
              results: analysis.errors.map((message) => ({ path: null, ok: false, message })),
              running: false,
            }}
            onClose={() => setClosedRun(analysis.run)}
          />
        )
      )}
    </div>
  );
}

/** A job's failures, bottom right, with their reason (owner, 2026-12-07). They stay until closed. A few: one each; more:
 * one for all, the reasons are behind "Why" in the job bar. */
function notifyFailures(job: Job) {
  const failed = job.results.filter((r) => !r.ok);
  const name = (p: string | null) => (p ? p.split('/').pop()!.replace(/\.[^.]+$/, '') : JOB_FAILED[job.kind]);
  if (failed.length <= 3) {
    for (const r of failed) notify({ tone: 'danger', title: name(r.path), message: r.message, duration: null });
  } else {
    notify({
      tone: 'danger',
      title: `${failed.length} tracks ${JOB_FAILED[job.kind].toLowerCase()}`,
      message: 'The reasons are under “Why”, in the bar at the bottom.',
      duration: null,
    });
  }
}

const JOB_FAILED = { analyse: 'Not analysed', master: 'Not mastered', undo: 'Not restored', replace: 'Not replaced', add: 'Not added' };

const percent = (job: Job) => (job.total ? Math.round((job.done / job.total) * 100) : 0);

const JOB_VERBS = { analyse: 'Analysing', master: 'Mastering', undo: 'Restoring', replace: 'Replacing', add: 'Adding' };
const JOB_DONE = { analyse: 'Analysed', master: 'Mastered', undo: 'Restored', replace: 'Replaced', add: 'Added' };

/** In the veil's card: how far, the details. */
function JobVeil(props: { pct: number; lines: string[] }) {
  return (
    <>
      <Progress value={props.pct} aria-label="Progress" />
      <p class="mz-veil-pct">{props.pct}%</p>
      {props.lines.map((l) => (
        <p key={l}>{l}</p>
      ))}
    </>
  );
}

/** A job waiting its turn, in a few words: "mastering 3 in House". */
const queuedLabel = (j: Job) =>
  `${JOB_VERBS[j.kind].toLowerCase()} ${j.total}${j.crate ? ` in ${j.crate.split('%%').pop()}` : ''}`;

function JobBar(props: { job: Job; onClose: () => void; hint?: string }) {
  const { job } = props;
  const failed = job.results.filter((r) => !r.ok);
  const [open, setOpen] = useState(false);
  // Notifications sit in the corner above this bar, not over its buttons: they read its height (its "why" list too)
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = bar.current;
    if (!el) return;
    const root = document.documentElement;
    const watch = new ResizeObserver(() => root.style.setProperty('--mz-jobbar-h', `${el.offsetHeight}px`));
    watch.observe(el);
    return () => {
      watch.disconnect();
      root.style.removeProperty('--mz-jobbar-h');
    };
  }, []);
  return (
    <footer class="mz-jobbar" ref={bar}>
      <Progress size="thin" value={job.total ? Math.round((job.done / job.total) * 100) : 100} aria-label="Job progress" />
      <div class="mz-jobbar-row">
        {job.running ? (
          <span>
            {JOB_VERBS[job.kind]} {Math.min(job.total, job.done + (job.kind === 'analyse' ? 0 : 1))}/{job.total}
            {job.current && <span class="mz-muted"> · {job.current}</span>}
            {(job.queue?.length ?? 0) > 0 && <span class="mz-muted"> · then {job.queue!.map(queuedLabel).join(', ')}</span>}
            {props.hint && <span class="mz-muted"> · {props.hint}</span>}
          </span>
        ) : (
          <span>
            {JOB_DONE[job.kind]}{' '}
            {job.total - failed.length}/{job.total}
            {failed.length > 0 && <span class="mz-danger"> · {failed.length} not done</span>}
          </span>
        )}
        <span class="grow" />
        {failed.length > 0 && (
          <Button variant="link" onClick={() => setOpen(!open)}>
            {open ? 'Hide' : 'Why'}
          </Button>
        )}
        {!job.running && (
          <Button variant="link" onClick={props.onClose}>
            Close
          </Button>
        )}
      </div>
      {open && (
        <ul class="mz-failures">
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
