// The tracks of the chosen crate: file quality, loudness, what Masterz did or would do. On BeastUI's table.
import { Button, Checkbox, compareText, Popover, Progress, SortHeader, Tooltip, useSort } from '@beastui/preact';
import { Fragment } from 'preact';
import type { ComponentChildren, VNode } from 'preact';
import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import type { Settings, Track } from './api.ts';
import { canMaster, canUndo, FORMAT_NAME, LOSSLESS_ONLY, MASTERABLE, REPLACEABLE, statusOf, undoLabel } from './api.ts';
import { Player } from './Player.tsx';
import { whyBad } from './Quality.tsx';
import { ReplacePanel } from './Replace.tsx';
import { UnavailableButton } from './Unavailable.tsx';

export const FLAG_LABELS: Record<string, { label: string; warn: boolean; title: string }> = {
  'low-bitrate': { label: 'Low quality', warn: true, title: 'Below your minimum quality: look for a better copy' },
  'fake-quality': { label: 'Fake quality', warn: true, title: 'Claims high quality, but its treble stops early: made from a worse file' },
  clipped: { label: 'Clipped', warn: true, title: 'Distortion baked into the master: look for another release' },
  dense: { label: 'Dense master', warn: false, title: 'Little room between peaks and average: turned down less' },
};

// One line per track: the file's quality, then its most telling flag; the others behind "+n", in a popover
const TAG_ORDER = ['source', 'fake-quality', 'clipped', 'low-bitrate', 'replaced', 'dense'];
/** Mastered anyway from a low-bitrate MP3: the file says 320k now, its sound doesn't (owner, 2026-12-22). */
const fromSource = (source: string) => ({
  label: `From ${source.replace(/^MP3 /, '')}`,
  warn: true,
  title: `Made from an ${source}: a better copy is still worth finding. Undo mastering first, then Replace.`,
});
const REPLACED = { label: 'Replaced', warn: false, title: 'Replaced by a better copy; the old file is in the backup folder' };

/** The file's format, by its usual name: an .m4a is ALAC or AAC. */
const formatOf = (t: Track) => (t.quality && !t.quality.startsWith('WAV/AIFF') ? t.quality.split(' ')[0] : t.format === 'aif' ? 'AIFF' : t.format.toUpperCase());

/** "WAV/AIFF 16-bit" is the measure's wording for both; the file knows which one it is: "WAV 16-bit", "AIFF 16-bit". */
const fileLabel = (t: Track) => {
  const q = t.quality ?? t.format.toUpperCase();
  return q.startsWith('WAV/AIFF') ? q.replace('WAV/AIFF', t.format === 'wav' ? 'WAV' : 'AIFF') : q;
};

/** A row's detail opens, and closes, like the segmented control's thumb moves (BeastUI's duration and easing): its
 * height goes from 0 to its own and back, clipped while it moves only (focus rings, tooltips). A row that is closed to
 * open another one goes the same way, at the same time (the table's `leaving`). BeastUI #21. */
const REVEAL_MS = 260; // --b-duration-3 (240) and a little more, before the closing row is taken out

function Reveal(props: { kind: 'player' | 'replace'; closing?: boolean; children: ComponentChildren }) {
  const still = useRef(window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [open, setOpen] = useState(still.current);
  const [done, setDone] = useState(still.current);
  useEffect(() => {
    if (still.current) return;
    const id = requestAnimationFrame(() => requestAnimationFrame(() => setOpen(true)));
    return () => cancelAnimationFrame(id);
  }, []);
  const settled = done && !props.closing;
  return (
    <div
      class="mz-reveal"
      data-open={(open && !props.closing) || undefined}
      data-settled={settled || undefined}
      data-kind={props.kind}
      onTransitionEnd={(e) => e.target === e.currentTarget && setDone(true)}
    >
      <div class="mz-reveal-inner">
        <div class="mz-reveal-pad">{props.children}</div>
      </div>
    </div>
  );
}

/** What a flag says: "low quality" names the user's own minimum (Settings > Quality). */
// A loud MP3 "clipped" once decoded: turning it down brings its peaks back under 0 dB, nothing re-encoded (2026-12-19)
const CLIPPED_FIXED = { label: 'Clipped', warn: false, title: 'Peaks over 0 dB once decoded, not in the file: turning it down brings them back under, without re-encoding' };

export function flagInfo(key: string, settings?: Settings, t?: Track) {
  if (key === 'clipped' && t && t.redownload === false) return CLIPPED_FIXED;
  const f = FLAG_LABELS[key];
  if (key !== 'low-bitrate' || !settings) return f;
  const min = settings.min_bitrate_kbps >= LOSSLESS_ONLY ? 'lossless only' : `${settings.min_bitrate_kbps} kbps`;
  return { ...f, title: `Below your minimum (${min}): look for a better copy` };
}

/** The format, then the most telling flag if it fits, the others behind "+n". The column's width is fixed, so a flag that
 * would be cut goes behind "+n" too (owner, 2026-12-18): measured once drawn, before it shows. Its `key` is what it says,
 * so other tags are measured again. */
function FileTags(props: { format: string; tags: { label: string; warn: boolean; title: string }[] }) {
  const { format, tags } = props;
  const box = useRef<HTMLSpanElement>(null);
  const [fold, setFold] = useState(false);
  useLayoutEffect(() => {
    const measure = () => box.current && box.current.scrollWidth > box.current.clientWidth && setFold(true);
    measure();
    document.fonts.ready.then(measure); // a font that comes late is wider or narrower than the one it replaces
  }, []);
  const first = fold ? undefined : tags[0];
  const rest = first ? tags.slice(1) : tags;
  return (
    <span class="mz-tags" ref={box} data-test-tracks-file-tags>
      {/* A file format is a unit: its capitals stay in the tool theme */}
      <span class="b-tag b-keep">{format}</span>
      {first && (
        <Tooltip content={first.title}>
          <span class="b-tag" data-variant={first.warn ? 'warn' : undefined} tabIndex={0}>
            {first.label}
          </span>
        </Tooltip>
      )}
      {rest.length > 0 && (
        <HoverPopover
          label="File tags"
          onFocus
          trigger={
            <button
              type="button"
              class="b-tag"
              aria-label={`${rest.length} more: ${rest.map((x) => x.label).join(', ')}`}
              data-test-tracks-more-tags
              onClick={(e) => e.stopPropagation()}
            >
              +{rest.length}
            </button>
          }
        >
          <ul class="mz-more-tags" data-test-tracks-more-tags-list onClick={(e) => e.stopPropagation()}>
            {rest.map((x) => (
              <li key={x.label}>
                <span class="b-tag" data-variant={x.warn ? 'warn' : undefined}>
                  {x.label}
                </span>
                <span>{x.title}</span>
              </li>
            ))}
          </ul>
        </HoverPopover>
      )}
    </span>
  );
}

/** What a track's file says about itself: its format, and its flags, the most telling first. */
function fileTags(t: Track, settings: Settings) {
  const source = t.masterz?.source;
  const keys = [...(source ? ['source'] : []), ...(t.flags ?? []).filter((f) => FLAG_LABELS[f]), ...(t.replaced ? ['replaced'] : [])];
  keys.sort((a, b) => TAG_ORDER.indexOf(a) - TAG_ORDER.indexOf(b));
  return keys.map((k) => (k === 'source' ? fromSource(source!) : k === 'replaced' ? REPLACED : flagInfo(k, settings, t)!));
}

/** A popover that also opens on hover (and on keyboard focus with `onFocus`). Hover card (BeastUI #12): built here until
 * it ships. */
function HoverPopover(props: { label: string; trigger: VNode<any>; onFocus?: boolean; children: ComponentChildren }) {
  const [open, setOpen] = useState(false);
  const timer = useRef<number>(0);
  const later = (v: boolean) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setOpen(v), 0);
  };
  return (
    <span
      class="mz-also-wrap"
      onPointerEnter={(e) => e.pointerType === 'mouse' && later(true)}
      onPointerLeave={() => later(false)}
      onFocusIn={(e) => props.onFocus && (e.target as Element).matches(':focus-visible') && later(true)}
      onFocusOut={() => props.onFocus && later(false)}
    >
      <Popover open={open} onOpenChange={setOpen} label={props.label} trigger={props.trigger}>
        {props.children}
      </Popover>
    </span>
  );
}

// The change in dB, with a real minus sign
const dB = (x: number) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(1);

/** Loudness on a line from −20 to −4 LUFS (88 px): the target range (box), where the track is or was (hollow dot),
 * where it goes (dashed, small dot) or went (filled dot). */
export function LoudnessLine(props: { from: number; to: number | null; done: boolean; target: number; tolerance: number }) {
  const { from, to, done } = props;
  const L = 88;
  const x = (lufs: number) => 5 + ((Math.max(-20, Math.min(-4, lufs)) + 20) / 16) * L;
  const lo = x(props.target - props.tolerance);
  const hi = x(props.target + props.tolerance);
  const n = (v: number) => v.toFixed(1).replace('-', '−');
  // What the line stands for, on hover: where the track was, where it goes or went, and the range it aims at
  const what =
    to === null
      ? `${n(from)} LUFS, inside the target range`
      : done
        ? `Was ${n(from)} LUFS, now ${n(to)}`
        : `${n(from)} LUFS now, ${n(to)} once mastered`;
  const range = `Target ${n(props.target)} ± ${props.tolerance} LUFS`;
  return (
    <Tooltip content={`${what}. ${range}.`}>
    <svg class="mz-ll" width={L + 10} height={16} viewBox={`0 0 ${L + 10} 16`} role="img" aria-label={`${from.toFixed(1)} LUFS`}>
      <line class="axis" x1={5} x2={5 + L} y1={8} y2={8} />
      <rect class="band-fill" x={lo} y={3} width={hi - lo} height={10} rx={1} />
      <rect class="band" x={lo} y={3} width={hi - lo} height={10} rx={1} />
      {to !== null && <line class="path" x1={x(from)} x2={x(to)} y1={8} y2={8} />}
      {done && to !== null ? (
        <>
          <circle class="now" cx={x(from)} cy={8} r={2.5} />
          <circle class="to" cx={x(to)} cy={8} r={3.5} />
        </>
      ) : (
        <>
          <circle class="now" cx={x(from)} cy={8} r={3.5} />
          {to !== null && <circle class="to" cx={x(to)} cy={8} r={2} />}
        </>
      )}
    </svg>
    </Tooltip>
  );
}

function Meter(props: { t: Track; settings: Settings }) {
  const { t, settings } = props;
  if (t.lufs === undefined && !t.masterz) return null;
  const from = t.masterz ? t.masterz.lufs_before : t.lufs!;
  const to = t.masterz
    ? t.masterz.lufs_after
    : t.verdict === 'turn-down' || t.verdict === 'bring-up'
      ? t.lufs! + t.gain_db!
      : null;
  return <LoudnessLine from={from} to={to} done={!!t.masterz} target={settings.target_lufs} tolerance={settings.tolerance_lu} />;
}

// Status: the glyph's shape says the state, colour only adds to it.
const GLYPHS = {
  todo: <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" />,
  half: (
    <>
      <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" />
      <path d="M6 1.5a4.5 4.5 0 0 1 0 9z" fill="currentColor" />
    </>
  ),
  ok: (
    <>
      <circle cx="6" cy="6" r="5" fill="currentColor" />
      <path d="M3.6 6.1l1.7 1.7 3.1-3.4" fill="none" stroke="var(--b-color-surface)" stroke-width="1.3" />
    </>
  ),
  full: <circle cx="6" cy="6" r="5" fill="currentColor" />,
  redl: (
    <>
      <path d="M6 1l5 5-5 5-5-5z" fill="none" stroke="currentColor" />
      <path d="M6 3.6v3" stroke="currentColor" />
      <circle cx="6" cy="8.4" r=".6" fill="currentColor" />
    </>
  ),
  na: <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" stroke-dasharray="2 2" />,
  miss: <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" stroke="currentColor" stroke-width="1.2" />,
};

/** A job on these tracks: the ones worked on now, the ones waiting their turn. */
export type Work = {
  kind: 'master' | 'undo' | 'replace';
  active: Set<string>;
  waiting: Set<string>;
  progress: Record<string, [string, number]>; // the active ones: step, fraction done (mastering reports it)
};
const WORKING = { master: 'Mastering', undo: 'Restoring', replace: 'Replacing' };

/** A track being worked on: one bar across loudness, punch and status (owner, 2026-12-07), filled by the steps the
 * mastering reports; restoring has none, so its bar sways. */
function Working(props: { t: Track; work: Work }) {
  const { t, work } = props;
  const [step, fraction] = work.progress[t.path] ?? [null, null];
  const pct = fraction === null ? undefined : Math.round(fraction * 100);
  return (
    <div class="mz-working">
      <span class="mz-working-label">
        {WORKING[work.kind]}
        {step && <span class="mz-muted"> · {step}</span>}
      </span>
      <Progress value={pct} aria-label={`${WORKING[work.kind]} ${t.name}`} valueText={step ?? undefined} />
      <span class="mz-num mz-working-pct">{pct === undefined ? '' : `${pct}%`}</span>
    </div>
  );
}

function Status(props: { t: Track; work: Work | null }) {
  const { t, work } = props;
  if (work?.waiting.has(t.path))
    return (
      <span class="mz-status" data-tone="muted">
        <svg viewBox="0 0 12 12" aria-hidden="true">
          {GLYPHS.na}
        </svg>
        Waiting
      </span>
    );
  const s = statusOf(t);
  const show = (glyph: keyof typeof GLYPHS, label: string, after?: string, tone?: 'danger' | 'muted', why?: string) => (
    <span class="mz-status" data-tone={tone}>
      <svg viewBox="0 0 12 12" aria-hidden="true">
        {GLYPHS[glyph]}
      </svg>
      <span class="text">
        {label}
        {after && <span class="after">{after}</span>}
      </span>
      {(why ?? (t.left_alone && !t.masterz ? t.left_alone : null)) && (
        <Tooltip content={why ?? t.left_alone!}>
          <button type="button" class="mz-info" aria-label="Why" onClick={(e) => e.stopPropagation()}>
            i
          </button>
        </Tooltip>
      )}
    </span>
  );
  if (s === 'missing') return show('miss', 'File missing', undefined, 'danger');
  if (s === 'unmeasured') return show('na', 'Not analysed', undefined, 'muted');
  if (s === 'stale')
    return show(
      'todo',
      'Settings changed',
      undefined,
      undefined,
      t.has_backup
        ? 'Mastered with other settings. Master makes it again from the original; if the original suits the new settings, it is just put back.'
        : "Mastered with other settings, but there's no backup of the original to start from, so it can't be made again.",
    );
  if (s === 'mastered' && !t.masterz) return show('ok', 'Left as is');
  if (s === 'mastered') return show('ok', 'Mastered', dB(t.masterz!.lufs_after - t.masterz!.lufs_before));
  if (s === 'redownload') return show('redl', 'Re-download', undefined, 'danger');
  if (t.becomes) {
    const to = t.becomes.toUpperCase();
    const why = `Master makes it ${/^[AEFM]/.test(to) ? 'an' : 'a'} ${FORMAT_NAME[t.becomes]}, then it goes into Serato. Or keep it as ${formatOf(t)}${MASTERABLE.includes(t.format) ? '' : ", which Masterz can't master yet"}.`;
    if (t.verdict === 'bring-up' && !t.redownload) return show('todo', `Bring up, to ${to}`, dB(t.gain_db!), undefined, why);
    if (t.verdict === 'turn-down' && !t.redownload) return show('half', `Turn down, to ${to}`, dB(t.gain_db!), undefined, why);
    return show('todo', `Convert to ${to}`, undefined, undefined, why);
  }
  if (s === 'todo' && !MASTERABLE.includes(t.format)) return show('na', `${t.format.toUpperCase()} not handled yet`, undefined, 'muted');
  if (t.verdict === 'bring-up') return show('todo', 'Bring up', dB(t.gain_db!));
  if (t.verdict === 'turn-down') return show('half', 'Turn down', dB(t.gain_db!));
  if (t.verdict === 'loud') return show('full', 'Loud, kept');
  return show('ok', 'In range');
}

// An open cardboard box: close to Serato's idea of a crate, not its icon
const CRATE_GLYPH = (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M4.5 10h15v10h-15z" />
    <path d="M4.5 10 2.5 6h7.5l2 4" />
    <path d="M19.5 10l2-4H14l-2 4" />
    <path d="M9.5 14h5" />
  </svg>
);

const crateLabel = (c: string) => c.split('%%').join(' / ');

/** The other crates a track is in: a tag with their count, the list on hover or click, a click opens one.
 * Clickable tag (BeastUI #10): built here until it ships. */
function OtherCrates(props: { others: string[]; onOpen: (name: string) => void }) {
  const n = props.others.length;
  return (
    <HoverPopover
      label="Also in"
      trigger={
        <button type="button" class="b-tag mz-also-tag" aria-label={`Also in ${n} other crate${n > 1 ? 's' : ''}`} onClick={(e) => e.stopPropagation()}>
          <span>{n}</span>
          {CRATE_GLYPH}
        </button>
      }
    >
      <div class="mz-also" onClick={(e) => e.stopPropagation()}>
        {props.others.map((c) => (
          <button key={c} type="button" class="b-menu-item" onClick={() => props.onOpen(c)}>
            {crateLabel(c)}
          </button>
        ))}
      </div>
    </HoverPopover>
  );
}

const STATUS_ORDER = ['todo', 'stale', 'redownload', 'mastered', 'fine', 'unmeasured', 'missing'];
const VERDICTS = ['bring-up', 'turn-down', 'in-range', 'loud'];
const num = (a: number | undefined, b: number | undefined) => (a ?? -100) - (b ?? -100);
// Lossless (no bitrate) above every bitrate; unknown below
const kbps = (t: Track) => (t.bitrate_kbps === null ? 10000 : (t.bitrate_kbps ?? -1));
const statusRank = (t: Track) => STATUS_ORDER.indexOf(statusOf(t)) * 100 + (t.verdict ? VERDICTS.indexOf(t.verdict) : 0);
const COMPARE = {
  position: (a: Track, b: Track) => (a.position ?? Number.MAX_SAFE_INTEGER) - (b.position ?? Number.MAX_SAFE_INTEGER),
  name: (a: Track, b: Track) => compareText(a.name, b.name),
  file: (a: Track, b: Track) => kbps(a) - kbps(b),
  lufs: (a: Track, b: Track) => num(a.lufs, b.lufs),
  plr: (a: Track, b: Track) => num(a.plr, b.plr),
  status: (a: Track, b: Track) => statusRank(a) - statusRank(b),
};

const COLUMNS = 9;

/** A file to re-download (low bitrate, missing treble or clipped): exactly the rows whose status says "re-download", the
 * ones Replace is for (owner, 2026-12-18: clipped too, a new copy is wanted whenever the status asks for one). */
const poor = (t: Track) => statusOf(t) === 'redownload';

export function Tracks(props: {
  crate: string;
  tracks: Track[];
  settings: Settings;
  selected: Set<string>;
  onToggle: (path: string) => void;
  onToggleAll: (all: boolean) => void;
  canWrite: boolean; // Serato closed and no job running
  why: string; // why not, when it can't
  onReplace: (path: string, id: string, filename: string, repair: boolean) => void;
  demo: boolean; // the hosted demo: Replace needs a file from the visitor's disk, so it is shown greyed with its reason
  onOpenCrate: (name: string) => void;
  onUndo: (path: string) => void;
  onMaster: (path: string) => void;
  onKeepFormat: (path: string) => void; // not converted: into Serato as it is
  work: Work | null; // a job on some of these tracks
}) {
  const { settings, selected } = props;
  // Other crates: not this one, nor its subcrates (a parent crate shows them all)
  const others = (t: Track) => t.crates.filter((c) => c !== props.crate && !c.startsWith(`${props.crate}%%`));
  // Click: ascending, again: descending, again: back to the crate's order.
  const sort = useSort(props.tracks, { ...COMPARE, crates: (a: Track, b: Track) => others(a).length - others(b).length });
  const tracks = sort.rows;
  // No sort chosen is the crate's order: "#" says so, with its arrow. Its click reverses it, the next one comes back.
  const byPosition = {
    state: sort.state ?? ({ key: 'position', direction: 'ascending' } as const),
    toggle: () => sort.setState(sort.state ? null : { key: 'position', direction: 'descending' }),
  };
  // One panel under a row at a time: listening or replacing. The one before closes as the next opens: `leaving` keeps
  // its row until it has folded away.
  type Panel = { path: string; what: 'listen' | 'replace' };
  const [panel, setPanelNow] = useState<Panel | null>(null);
  const [leaving, setLeaving] = useState<Panel | null>(null);
  const leaveTimer = useRef(0);
  const setPanel = (next: Panel | null) => {
    clearTimeout(leaveTimer.current);
    if (panel && next?.path !== panel.path && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setLeaving(panel);
      leaveTimer.current = window.setTimeout(() => setLeaving(null), REVEAL_MS);
    } else {
      setLeaving(null);
    }
    setPanelNow(next);
  };
  const { work } = props;
  const busyRow = (path: string) => !!work && (work.active.has(path) || work.waiting.has(path));
  // A track's file is about to be replaced: its player closes (it would play a file that's going away)
  useEffect(() => {
    if (panel && busyRow(panel.path)) setPanel(null);
  }, [work, panel?.path]);
  // An open track stays open only while it's on screen (owner, 2026-12-14): another crate, or the track gone from this
  // list (another filter, or its status moved it to another one), closes it, so it doesn't come back open later.
  const shut = () => {
    clearTimeout(leaveTimer.current);
    setLeaving(null);
    setPanelNow(null);
  };
  useEffect(shut, [props.crate]);
  useEffect(() => {
    if (panel && !props.tracks.some((t) => t.path === panel.path)) shut();
  }, [props.tracks, panel?.path]);
  const someChecked = tracks.some((t) => selected.has(t.path));
  const allChecked = tracks.length > 0 && tracks.every((t) => selected.has(t.path));
  if (tracks.length === 0)
    return (
      <div class="b-empty">
        <p class="b-empty__title">No tracks here</p>
        <p class="b-empty__description">Try another filter, or add tracks to this crate.</p>
      </div>
    );
  return (
    <>
    {tracks.some((t) => t.becomes) && (
      <p class="mz-legend" data-test-tracks-legend>
        <span class="mz-legend-key" aria-hidden="true" />
        Greyed tracks aren't in Serato yet: master them to convert them, or keep their format.
      </p>
    )}
    <table class="b-table mz-tracks">
      <thead>
        <tr>
          <th data-select>
            <Checkbox checked={allChecked} indeterminate={someChecked && !allChecked} onChange={() => props.onToggleAll(!allChecked)} aria-label="Select all" />
          </th>
          <SortHeader column="position" sort={byPosition} align="end">
            #
          </SortHeader>
          <SortHeader column="name" sort={sort} grow>
            Track
          </SortHeader>
          <SortHeader column="crates" sort={sort}>
            Crates
          </SortHeader>
          <SortHeader column="file" sort={sort}>
            File
          </SortHeader>
          <SortHeader column="lufs" sort={sort} align="end">
            <Tooltip content="How loud the track is on average, in LUFS. Closer to 0 is louder.">
              <span>Loudness</span>
            </Tooltip>
          </SortHeader>
          <th data-line>
            <span class="mz-hidden">Loudness line</span>
          </th>
          <SortHeader column="plr" sort={sort} align="end">
            <Tooltip content="Room between the peaks and the average loudness, in dB. More keeps the kicks jumping out.">
              <span>Punch</span>
            </Tooltip>
          </SortHeader>
          <SortHeader column="status" sort={sort}>
            Status
          </SortHeader>
        </tr>
      </thead>
      <tbody>
        {tracks.map((t) => {
          const s = statusOf(t);
          const here = panel?.path === t.path ? panel : null;
          const gone = !here && leaving?.path === t.path ? leaving : null; // folding away
          const shown = here ?? gone;
          const open = !!here;
          const also = others(t);
          const busy = busyRow(t.path);
          const toggleListen = () => t.exists && !busy && setPanel(here ? null : { path: t.path, what: 'listen' });
          // Replace only where the file is poor (owner, 2026-12-07): low bitrate or missing treble. On the closed row's
          // hover, and among the open row's actions
          const replace = (inRow: boolean) =>
            poor(t) &&
            t.exists &&
            !busy &&
            (props.demo || !REPLACEABLE.includes(t.format) ? (
              // Shown, greyed, with its reason: in the demo, so a visitor sees it exists; on a WAV or AIFF, until supported
              <UnavailableButton
                variant="danger"
                class={inRow ? 'mz-row-action' : undefined}
                aria-label={`Replace ${t.name} with a better copy, not available`}
                why={
                  props.demo
                    ? 'Replace swaps in a better copy of the track from your disk, keeping its Serato data. Not in the demo: it is in the app you download.'
                    : 'Replace works on MP3 only for now: WAV and AIFF are planned.'
                }
              >
                Replace
              </UnavailableButton>
            ) : (
              <Button
                variant="danger"
                class={inRow ? 'mz-row-action' : undefined}
                aria-label={`Replace ${t.name} with a better copy`}
                data-test-tracks-replace
                onClick={(e) => {
                  e.stopPropagation();
                  setPanel({ path: t.path, what: 'replace' });
                }}
              >
                Replace
              </Button>
            ));
          return (
            <Fragment key={t.path}>
              <tr
                data-selected={selected.has(t.path) || undefined}
                data-open={!!shown || undefined} // also while folding away: the row's own bottom line only comes back once the detail is closed
                data-clickable={(t.exists && !busy) || undefined}
                data-working={busy || undefined}
                data-missing={!t.exists || undefined}
                data-held={!!t.becomes || undefined} // not in Serato until it's converted
                data-test-tracks-row={t.name}
                onClick={toggleListen}
              >
                <td
                  data-select
                  onClick={(e) => {
                    e.stopPropagation(); // the checkbox's cell selects, the rest of the row opens the player
                    if (e.target === e.currentTarget && !busy) props.onToggle(t.path);
                  }}
                >
                  <Checkbox checked={selected.has(t.path)} disabled={busy} onChange={() => props.onToggle(t.path)} aria-label={`Select ${t.name}`} />
                </td>
                <td data-position data-align="end" class="mz-num" data-test-tracks-position>
                  {t.position}
                </td>
                <td data-grow title={t.path}>
                  {/* The row opens on click; the name is the button that does it for the keyboard. No chevron (owner,
                      2026-12-23): the open row says so by its tint and its panel */}
                  <button
                    type="button"
                    class="b-table-open"
                    aria-expanded={open}
                    disabled={!t.exists || busy}
                    data-test-tracks-open
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleListen();
                    }}
                  >
                    {t.name}
                  </button>
                </td>
                <td data-crates>
                  {also.length > 0 && <OtherCrates others={also} onOpen={props.onOpenCrate} />}
                  {t.waiting_for.length > 0 && t.crates.length === 0 && !t.becomes && (
                    <span class="mz-waiting" title={`Goes into ${t.waiting_for.map(crateLabel).join(', ')} once Serato is closed`}>
                      when Serato closes
                    </span>
                  )}
                </td>
                <td data-file>
                  <FileTags key={`${fileLabel(t)} ${fileTags(t, settings).map((x) => x.label)}`} format={fileLabel(t)} tags={fileTags(t, settings)} />
                </td>
                {work?.active.has(t.path) ? (
                  <td colSpan={4}>
                    <Working t={t} work={work} />
                  </td>
                ) : (
                  <>
                    <td data-align="end" data-lufs class="mz-num">
                      {t.lufs !== undefined ? t.lufs.toFixed(1) : '·'}
                    </td>
                    <td data-line>
                      <Meter t={t} settings={settings} />
                    </td>
                    <td data-align="end" data-punch class="mz-num">
                      {t.plr !== undefined ? t.plr.toFixed(1) : '·'}
                    </td>
                    <td data-status data-action={(!busy && !open && poor(t) && t.exists) || undefined} data-undo={(!busy && !open && canUndo(t)) || undefined} data-keep={(!!t.becomes && !busy && !open) || undefined}>
                      <Status t={t} work={work} />
                    {t.becomes && !busy && !open && (
                      <Button
                        variant="secondary"
                        class="mz-row-action"
                        disabled={!props.canWrite}
                        title={props.canWrite ? `Don't convert it: it goes into Serato as ${formatOf(t)}${MASTERABLE.includes(t.format) ? '' : `. Masterz can't master ${formatOf(t)} yet`}` : props.why}
                        aria-label={`Keep ${t.name} as ${formatOf(t)}`}
                        data-test-tracks-keep-format
                        onClick={(e) => {
                          e.stopPropagation();
                          props.onKeepFormat(t.path);
                        }}
                      >
                        Keep as {formatOf(t)}
                      </Button>
                    )}
                    {canUndo(t) && !busy && !open && (
                      // (an open row has its own Undo in the player)
                      // One track back one step, from its row (owner, 2026-12-07); the toolbar's Undo does a selection
                      <Button
                        variant="secondary"
                        class="mz-row-action"
                        disabled={!props.canWrite}
                        title={props.canWrite ? (t.masterz ? 'Back to the original' : 'Back to the file it replaced') : props.why}
                        aria-label={`${undoLabel(t)}: ${t.name}`}
                        data-test-tracks-undo
                        onClick={(e) => {
                          e.stopPropagation();
                          props.onUndo(t.path);
                        }}
                      >
                        {undoLabel(t)}
                      </Button>
                    )}
                    {!open && replace(true)}
                    </td>
                  </>
                )}
              </tr>
              {shown && (
                <tr data-detail>
                  <td colSpan={COLUMNS}>
                    <Reveal kind={shown.what === 'listen' ? 'player' : 'replace'} closing={!!gone}>
                    {shown.what === 'listen' ? (
                      <Player
                        track={t}
                        settings={settings}
                        // This track alone, from its open row (owner, 2026-12-07)
                        actions={
                          <>
                            {canUndo(t) && (
                              <Button disabled={!props.canWrite} title={props.canWrite ? undefined : props.why} onClick={() => props.onUndo(t.path)} data-test-player-undo>
                                {undoLabel(t)}
                              </Button>
                            )}
                            {t.becomes && (
                              <Button disabled={!props.canWrite} title={props.canWrite ? undefined : props.why} onClick={() => props.onKeepFormat(t.path)} data-test-player-keep-format>
                                Keep as {formatOf(t)}
                              </Button>
                            )}
                            {canMaster(t) && (
                              <Button disabled={!props.canWrite} title={props.canWrite ? undefined : props.why} onClick={() => props.onMaster(t.path)} data-test-player-master>
                                {statusOf(t) === 'stale' ? 'Make again with the new settings' : t.becomes ? `Master to ${FORMAT_NAME[t.becomes]}` : 'Master this track'}
                              </Button>
                            )}
                            {/* On the re-download list, mastered anyway: the owner's call, one track at a time (2026-12-19) */}
                            {statusOf(t) === 'redownload' && MASTERABLE.includes(t.format) && (t.verdict === 'bring-up' || t.verdict === 'turn-down') && (
                              <Tooltip content={`On the re-download list: ${whyBad(t.flags ?? [])}. Masters it as it is; a better copy is still worth finding.`}>
                                <Button disabled={!props.canWrite} onClick={() => props.onMaster(t.path)} data-test-player-master>
                                  Master anyway
                                </Button>
                              </Tooltip>
                            )}
                            {replace(false)}
                          </>
                        }
                      />
                    ) : (
                      <ReplacePanel
                        track={t}
                        canWrite={props.canWrite}
                        why={props.why}
                        onReplace={(id, filename, repair) => {
                          setPanel(null);
                          props.onReplace(t.path, id, filename, repair);
                        }}
                        onClose={() => setPanel(null)}
                      />
                    )}
                    </Reveal>
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
    </>
  );
}
