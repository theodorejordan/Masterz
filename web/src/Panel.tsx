// The side panel, opened from the top right: settings (appearance, mastering, quality), folders, how to read, about.
// Non-modal (BeastUI issue #6, built here until it ships): the page stays usable; a click anywhere else or Escape
// closes it, and the button that opens it toggles it.
import { Button, Field, NumberInput, SegmentedControl, Select, Switch } from '@beastui/preact';
import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import type { AddFormat, Demo, FolderKey, State } from './api.ts';
import { api, LOSSLESS_ONLY } from './api.ts';
import { FoldersTab } from './Folders.tsx';
import { Guide } from './Guide.tsx';
import { Changelog } from './Tour.tsx';

export type PanelTab = 'settings' | 'folders' | 'guide' | 'changelog' | 'about';
export const PANEL_ID = 'side-panel';

const TABS = [
  { value: 'settings', label: 'Settings' },
  { value: 'folders', label: 'Folders' },
  { value: 'guide', label: 'How to read' },
  { value: 'changelog', label: 'Changelog' },
  { value: 'about', label: 'About' },
] as const;

export function SidePanel(props: {
  open: boolean;
  tab: PanelTab;
  onTab: (t: PanelTab) => void;
  onClose: () => void;
  state: State | null;
  onSaved: (s: State) => void;
  onFoldersChanged: (kind: FolderKey) => void;
  onShowNew: () => void;
}) {
  const ref = useRef<HTMLElement>(null);
  const demo = !!props.state?.demo;

  useEffect(() => {
    if (!props.open) return;
    const outside = (e: PointerEvent) => {
      const t = e.target as Element;
      // The panel's own button toggles it: leave that click to the button
      if (!ref.current?.contains(t) && !t.closest(`[aria-controls="${PANEL_ID}"]`)) props.onClose();
    };
    const escape = (e: KeyboardEvent) => e.key === 'Escape' && props.onClose();
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [props.open]);

  return (
    <section class="mz-panel" id={PANEL_ID} ref={ref} data-open={props.open || undefined} aria-label="Settings, folders, how to read, changelog, about" inert={!props.open}>
      <div class="mz-panel-head">
        <SegmentedControl label="Panel" options={TABS} value={props.tab} onChange={props.onTab} />
        <span class="grow" />
        <Button variant="quiet" iconOnly aria-label="Close" onClick={props.onClose}>
          <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </Button>
      </div>
      <div class="mz-panel-body">
        {props.tab === 'settings' && props.state && <Settings state={props.state} onSaved={props.onSaved} />}
        {props.tab === 'folders' && (demo ? <FoldersOff /> : <FoldersTab onChanged={props.onFoldersChanged} />)}
        {props.tab === 'guide' && props.state && <Guide settings={props.state.settings} defaults={props.state.defaults} />}
        {props.tab === 'changelog' && <Changelog onShowNew={props.onShowNew} />}
        {props.tab === 'about' && <About demo={demo} />}
      </div>
    </section>
  );
}

// One tab for the settings (owner, 2026-12-07): appearance, mastering, quality, each a section. Every value is saved as
// it changes (no Save button): a switch or a choice at once, a number once typing pauses, never an out-of-range value
// (the field says so). The list reloads with the new verdicts (App's onSaved), and tracks mastered with other values
// show "Settings changed".
const LIMITS = { target: [-16, -6], budget: [0, 8], floor: [6, 16] } as const;
const SAVE_DELAY_MS = 600;

function Settings(props: { state: State; onSaved: (s: State) => void }) {
  const s = props.state.settings;
  const rec = props.state.defaults; // the recommended values, from the server
  const [target, setTarget] = useState<number | null>(s.target_lufs);
  const [budget, setBudget] = useState<number | null>(s.limit_budget_db);
  const [floor, setFloor] = useState<number | null>(s.punch_floor_db);
  const [turnDown, setTurnDown] = useState(s.turn_down);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const timer = useRef<number>(0);
  const latest = useRef(props);
  latest.current = props;
  useEffect(() => () => clearTimeout(timer.current), []);

  const post = async (body: Parameters<typeof api.saveSettings>[0]) => {
    try {
      const settings = await api.saveSettings(body);
      latest.current.onSaved({ ...latest.current.state, settings });
      setError(null);
      setSaved(true);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const change = (next: { target: number | null; budget: number | null; floor: number | null; turnDown: boolean }, delay: number) => {
    clearTimeout(timer.current);
    setSaved(false);
    const bad = (['target', 'budget', 'floor'] as const).find((k) => {
      const v = next[k];
      return v === null || v < LIMITS[k][0] || v > LIMITS[k][1];
    });
    if (bad) {
      const [lo, hi] = LIMITS[bad];
      const name = { target: 'Target loudness', budget: 'Limiting', floor: 'Punch' }[bad];
      setError(`${name}: a value from ${lo} to ${hi}. Not saved yet.`);
      return;
    }
    setError(null);
    timer.current = window.setTimeout(
      () => post({ target_lufs: next.target!, turn_down: next.turnDown, limit_budget_db: next.budget!, punch_floor_db: next.floor! }),
      delay,
    );
  };
  const edit = (key: 'target' | 'budget' | 'floor') => (v: number | null) => {
    const next = { target, budget, floor, turnDown, [key]: v };
    ({ target: setTarget, budget: setBudget, floor: setFloor })[key](v);
    change(next, SAVE_DELAY_MS);
  };
  const toggleTurnDown = (on: boolean) => {
    setTurnDown(on);
    change({ target, budget, floor, turnDown: on }, 0);
  };
  // A choice saves at once, with the mastering values as last saved (a number still being typed saves on its own)
  const choose = (patch: { min_bitrate_kbps?: number; target_format?: AddFormat }) => {
    setSaved(false);
    const c = latest.current.state.settings;
    post({ target_lufs: c.target_lufs, turn_down: c.turn_down, limit_budget_db: c.limit_budget_db, punch_floor_db: c.punch_floor_db, ...patch });
  };
  const tol = s.tolerance_lu;
  return (
    <div class="mz-settings">
      <section class="mz-fields mz-section" aria-labelledby="set-appearance">
        <h4 id="set-appearance">Appearance</h4>
        <Appearance />
      </section>

      <section class="mz-fields mz-section" aria-labelledby="set-mastering">
        <h4 id="set-mastering">Mastering</h4>
        <Field
          label="Target loudness"
          hint={
            <>
              Where tracks land, in LUFS. Within ±{tol} of it, a track is left alone.{' '}
              <Recommended>{rec.target_lufs} LUFS</Recommended>
            </>
          }
        >
          <NumberInput value={target} onChange={edit('target')} step={0.5} min={-16} max={-6} unit="LUFS" />
        </Field>
        <Field
          label="Most limiting when bringing up"
          hint={
            <>
              How far peaks may be pushed down to bring a quiet track up. 3 dB is transparent, 6 and more softens the kick.{' '}
              <Recommended>{rec.limit_budget_db} dB</Recommended>
            </>
          }
        >
          <NumberInput value={budget} onChange={edit('budget')} step={0.5} min={0} max={8} unit="dB" />
        </Field>
        <Field
          label="Punch to keep when bringing up"
          hint={
            <>
              Room kept between peaks and loudness, so kicks still jump out. A track brought up stops at{' '}
              {floor !== null ? `${(s.ceiling_dbtp - floor).toFixed(1)} LUFS` : 'its ceiling'} at most.{' '}
              <Recommended>{rec.punch_floor_db} dB</Recommended>
            </>
          }
        >
          <NumberInput value={floor} onChange={edit('floor')} step={0.5} min={6} max={16} unit="dB" />
        </Field>
        <div class="b-field">
          <Switch checked={turnDown} onChange={toggleTurnDown}>
            Turn louder tracks down to the target
          </Switch>
          <p class="b-field__hint">
            Volume down only; for <span class="b-keep">MP3</span> lossless, in 1.5 dB steps.{' '}
            <Recommended>{rec.turn_down ? 'on' : 'off'}</Recommended>
          </p>
        </div>
      </section>

      <section class="mz-fields mz-section" aria-labelledby="set-quality">
        <h4 id="set-quality">Quality</h4>
        <Field
          label="Quality you aim for"
          hint={
            <>
              What a lossless download becomes when you add it. <Recommended>{formatLabel(rec.target_format)}</Recommended>
            </>
          }
        >
          <Select options={FORMAT_OPTIONS} value={s.target_format} onChange={(v) => choose({ target_format: v })} />
        </Field>
        <FormatNote format={s.target_format} minKbps={s.min_bitrate_kbps} />
        <Field
          label="Flag files below"
          hint={
            <>
              Compressed files under this go on the re-download list and aren't mastered. Missing treble is always flagged.{' '}
              <Recommended>{minLabel(rec.min_bitrate_kbps)}</Recommended>
            </>
          }
        >
          <Select options={MIN_OPTIONS} value={String(s.min_bitrate_kbps)} onChange={(v) => choose({ min_bitrate_kbps: Number(v) })} />
        </Field>
      </section>

      <div class="mz-save" aria-live="polite">
        {error ? <p class="b-field__error">{error}</p> : saved ? <p class="mz-muted">Saved</p> : null}
      </div>
    </div>
  );
}

/** The recommended value, at the end of a hint. */
function Recommended(props: { children: ComponentChildren }) {
  return <span class="mz-recommended">Recommended: {props.children}.</span>;
}

const FORMAT_OPTIONS: { value: AddFormat; label: string }[] = [
  { value: 'mp3', label: 'MP3 320k' },
  { value: 'aiff', label: 'AIFF (lossless)' },
  { value: 'wav', label: 'WAV (lossless)' },
];
const MIN_OPTIONS = [
  { value: String(LOSSLESS_ONLY), label: 'Lossless only' },
  ...[320, 256, 224, 192, 160, 128].map((k) => ({ value: String(k), label: `${k} kbps` })),
];
const minLabel = (kbps: number) => MIN_OPTIONS.find((o) => o.value === String(kbps))?.label ?? `${kbps} kbps`;
const formatLabel = (f: AddFormat) => FORMAT_OPTIONS.find((o) => o.value === f)!.label;

/** What the chosen format does to a download, from add.py's `target_suffix`: a lossless source becomes the format
 * chosen, an MP3 stays as it is, any other compressed one (AAC) is made into an MP3. A lossy file never becomes
 * lossless: nothing to gain. Follows the choice. */
function FormatNote(props: { format: AddFormat; minKbps: number }) {
  const into = { mp3: 'MP3 320k', aiff: 'AIFF', wav: 'WAV' }[props.format];
  return (
    <div class="mz-formats" aria-live="polite">
      <ul>
        <li>
          <span class="mz-formats-from">WAV, AIFF, FLAC, ALAC</span>
          <span aria-hidden="true">→</span>
          <span>{into}</span>
        </li>
        <li>
          <span class="mz-formats-from">MP3</span>
          <span aria-hidden="true">→</span>
          <span>stays MP3</span>
        </li>
        <li>
          <span class="mz-formats-from">AAC</span>
          <span aria-hidden="true">→</span>
          <span>MP3 320k, re-encoded: one more lossy pass</span>
        </li>
      </ul>
      <p>
        A compressed file never becomes lossless: nothing to gain.
        {props.format !== 'mp3' && props.minKbps === LOSSLESS_ONLY && ' With "Lossless only" below, an MP3 you add is flagged.'}
      </p>
    </div>
  );
}

// Light or dark: data-mode on <html>, remembered in this browser (index.html applies it before the first paint).
type Mode = 'system' | 'light' | 'dark';
const MODE_KEY = 'masterz.appearance';

function Appearance() {
  const [mode, setMode] = useState<Mode>(() => (document.documentElement.dataset.mode as Mode | undefined) ?? 'system');
  const change = (m: Mode) => {
    setMode(m);
    if (m === 'system') delete document.documentElement.dataset.mode;
    else document.documentElement.dataset.mode = m;
    try {
      m === 'system' ? localStorage.removeItem(MODE_KEY) : localStorage.setItem(MODE_KEY, m);
    } catch {
      /* private window: not remembered */
    }
  };
  return (
    <>
      <div class="b-field">
        <span class="b-field__label">Mode</span>
        <SegmentedControl
          label="Mode"
          value={mode}
          onChange={change}
          options={[
            { value: 'system', label: 'System' },
            { value: 'light', label: 'Light' },
            { value: 'dark', label: 'Dark' },
          ]}
        />
        <p class="b-field__hint">System follows your Mac's setting. Remembered in this browser.</p>
      </div>
    </>
  );
}

// The demo has no folders of the visitor's: the tab stays, and says what it does in the app (owner, 2026-12-07)
function FoldersOff() {
  return (
    <div class="mz-demo-off">
      <h5>Not in the demo</h5>
      <p class="mz-muted">
        In the app you download, this tab connects your Serato library and sets the folders Masterz uses: where added
        tracks go, your downloads, Soulseek's (optional). The demo has no disk of yours to look at: it works on its own
        library, in a copy that is yours.
      </p>
    </div>
  );
}

function About(props: { demo: boolean }) {
  return (
    <>
      {props.demo && <Credits />}
      <div>
        <h4>masterz</h4>
        <p>
          Gets a DJ library to one loudness, so you stop riding the gain between tracks. Quiet tracks come up with a
          transparent limiter, loud ones go down without re-encoding, and tracks already in range are left alone. The
          dynamics stay; cues, beatgrid, play count and crates stay with each file.
        </p>
      </div>
      <div>
        <h5>How it works</h5>
        <ol>
          <li>Measure: loudness, peaks and file quality, read only.</li>
          <li>Master: the original is backed up first, Serato stays closed.</li>
          <li>Check: same timing to the sample, peaks under −1 dBTP, every tag kept. Undo puts the original back.</li>
        </ol>
      </div>
      <div class="mz-built">
        <h5>Built with BeastUI</h5>
        <p>A calm, outlined UI system: tokens, plain CSS and thin Preact components. Masterz uses its tool theme.</p>
        <a href="https://theodorejordan.github.io/BeastUI/" target="_blank" rel="noopener">
          theodorejordan.github.io/BeastUI
        </a>
        <span class="mz-version">
          masterz {__MASTERZ_VERSION__} · BeastUI {__BEASTUI_VERSION__} · tool
        </span>
      </div>
    </>
  );
}

// The demo's tracks: each one credited with its licence (CC BY asks for it)
function Credits() {
  const [demo, setDemo] = useState<Demo | null>(null);
  useEffect(() => {
    api.demo().then(setDemo).catch(() => setDemo(null));
  }, []);
  if (!demo) return null;
  return (
    <div class="mz-credits">
      <h5>The demo's tracks</h5>
      <p>
        Under free licences, from their artists. Some are turned into WAV, AIFF or a low-quality MP3 here, to show what
        Masterz does with each. Your copy is reset after {demo.reset_after_min} minutes away.
      </p>
      <ul>
        {demo.credits.map((c) => (
          <li key={c.file}>
            {c.source_page ? (
              <a href={c.source_page} target="_blank" rel="noopener">
                {c.artist} – {c.title}
              </a>
            ) : (
              `${c.artist} – ${c.title}`
            )}
            <span class="mz-muted">
              {[c.release, c.label, c.year].filter(Boolean).join(' · ')}
              {' · '}
              {c.licence_url ? (
                <a href={c.licence_url} target="_blank" rel="noopener">
                  {c.licence}
                </a>
              ) : (
                c.licence
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
