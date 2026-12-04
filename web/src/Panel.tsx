// The side panel, opened from the top right: mastering, folders, appearance, how to read, about.
// Non-modal (BeastUI issue #6, built here until it ships): the page stays usable; a click anywhere else or Escape
// closes it, and the button that opens it toggles it.
import { Button, Field, NumberInput, SegmentedControl, Switch } from '@beastui/preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import type { Demo, FolderKey, State } from './api.ts';
import { api } from './api.ts';
import { FoldersTab } from './Folders.tsx';
import { Guide } from './Guide.tsx';

export type PanelTab = 'mastering' | 'folders' | 'appearance' | 'guide' | 'about';
export const PANEL_ID = 'side-panel';

const TABS = [
  { value: 'mastering', label: 'Mastering' },
  { value: 'folders', label: 'Folders' },
  { value: 'appearance', label: 'Appearance' },
  { value: 'guide', label: 'How to read' },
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
}) {
  const ref = useRef<HTMLElement>(null);
  const demo = !!props.state?.demo;
  const tabs = demo ? TABS.filter((t) => t.value !== 'folders') : TABS; // the demo has no folders of the visitor's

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
    <section class="mz-panel" id={PANEL_ID} ref={ref} data-open={props.open || undefined} aria-label="Settings, folders, how to read, about" inert={!props.open}>
      <div class="mz-panel-head">
        <SegmentedControl label="Panel" options={tabs} value={props.tab} onChange={props.onTab} />
        <span class="grow" />
        <Button variant="quiet" iconOnly aria-label="Close" onClick={props.onClose}>
          <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </Button>
      </div>
      <div class="mz-panel-body">
        {props.tab === 'mastering' && props.state && <Mastering state={props.state} onSaved={props.onSaved} />}
        {props.tab === 'folders' && !demo && <FoldersTab onChanged={props.onFoldersChanged} />}
        {props.tab === 'appearance' && <Appearance />}
        {props.tab === 'guide' && props.state && <Guide settings={props.state.settings} />}
        {props.tab === 'about' && <About demo={demo} />}
      </div>
    </section>
  );
}

function Mastering(props: { state: State; onSaved: (s: State) => void }) {
  const s = props.state.settings;
  const [target, setTarget] = useState<number | null>(s.target_lufs);
  const [budget, setBudget] = useState<number | null>(s.limit_budget_db);
  const [floor, setFloor] = useState<number | null>(s.punch_floor_db);
  const [turnDown, setTurnDown] = useState(s.turn_down);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    if (target === null || budget === null || floor === null) return setError('Fill in every value.');
    setSaving(true);
    try {
      const settings = await api.saveSettings({ target_lufs: target, turn_down: turnDown, limit_budget_db: budget, punch_floor_db: floor });
      props.onSaved({ ...props.state, settings });
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };
  const tol = s.tolerance_lu;
  return (
    <div class="mz-fields">
      <p class="mz-lead">
        These values decide what happens to every track not mastered yet. Tracks already mastered keep their level; Undo
        then Master applies new values to them.
      </p>
      <Field
        label="Target loudness"
        hint={
          <>
            Where every track ends up, in LUFS: loudness as the ear hears it, over the whole track. Tracks within ±{tol} of
            it are in range and never touched. It sits below club releases (−6 to −9) on purpose: quiet tracks can come up
            without being squashed, and you make up the level once with the mixer gain.
          </>
        }
      >
        <NumberInput value={target} onChange={setTarget} step={0.5} unit="LUFS" />
      </Field>
      <Field
        label="Most limiting when bringing a track up"
        hint="How far the loudest peaks may be pushed down so a quiet track can come up. About 3 dB is transparent, 4–5 is usually fine on punchy tracks, 6 and more softens the kick. Higher brings more quiet tracks all the way to the target, at the cost of punch."
      >
        <NumberInput value={budget} onChange={setBudget} step={0.5} min={0} max={8} unit="dB" />
      </Field>
      <Field
        label="Punch to keep when bringing up"
        hint={
          <>
            The room a track keeps between its peaks and its loudness: what makes kicks and snares jump out. A track
            brought up never goes under it, so it stops at{' '}
            {floor !== null ? `${(s.ceiling_dbtp - floor).toFixed(1)} LUFS` : 'its ceiling'} at most, even if that's
            below the target. Lower lets dense tracks get louder; higher keeps more punch.
          </>
        }
      >
        <NumberInput value={floor} onChange={setFloor} step={0.5} min={6} max={16} unit="dB" />
      </Field>
      <div class="b-field">
        <Switch checked={turnDown} onChange={setTurnDown}>
          Turn louder tracks down to the target
        </Switch>
        <p class="b-field__hint">
          Volume down only. For <span class="b-keep">MP3</span> it's lossless: no re-encoding, in 1.5 dB steps. Dense
          masters only go down to the top of the range, since turned down they sound flatter still. Off: loud tracks are
          left as they are.
        </p>
      </div>
      <div class="mz-save">
        {error && <p class="b-field__error">{error}</p>}
        <Button onClick={save} pending={saving}>
          Save
        </Button>
      </div>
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
    <div class="mz-fields">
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
