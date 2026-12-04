// The tracks of the chosen crate: file quality, loudness, what Masterz did or would do. On BeastUI's table.
import { Button, Checkbox, compareText, Popover, SortHeader, Tooltip, useSort } from '@beastui/preact';
import { Fragment } from 'preact';
import { useRef, useState } from 'preact/hooks';
import type { Settings, Track } from './api.ts';
import { MASTERABLE, REPLACEABLE, statusOf } from './api.ts';
import { Player } from './Player.tsx';
import { ReplacePanel } from './Replace.tsx';

export const FLAG_LABELS: Record<string, { label: string; warn: boolean; title: string }> = {
  'low-bitrate': { label: 'Low bitrate', warn: true, title: 'Below 224 kbps: look for a better copy' },
  'fake-quality': { label: 'Fake quality', warn: true, title: 'Claims high quality, but its treble stops early: made from a worse file' },
  clipped: { label: 'Clipped', warn: true, title: 'Distortion baked into the master: look for another release' },
  dense: { label: 'Dense master', warn: false, title: 'Little room between peaks and average: turned down less' },
};

// One line per track: the file's quality, then its most telling flag; the others behind "+n", on hover
const TAG_ORDER = ['fake-quality', 'clipped', 'low-bitrate', 'replaced', 'dense'];
const REPLACED = { label: 'Replaced', warn: false, title: 'Replaced by a better copy; the old file is in the backup folder' };

function FileTags(props: { t: Track }) {
  const { t } = props;
  const keys = [...(t.flags ?? []).filter((f) => FLAG_LABELS[f]), ...(t.replaced ? ['replaced'] : [])];
  keys.sort((a, b) => TAG_ORDER.indexOf(a) - TAG_ORDER.indexOf(b));
  const info = (k: string) => (k === 'replaced' ? REPLACED : FLAG_LABELS[k]);
  const first = keys.length > 0 ? info(keys[0]) : null;
  return (
    <span class="mz-tags">
      {/* A file format is a unit: its capitals stay in the tool theme */}
      <span class="b-tag b-keep">{t.quality ?? t.format.toUpperCase()}</span>
      {first && (
        <Tooltip content={first.title}>
          <span class="b-tag" data-variant={first.warn ? 'warn' : undefined} tabIndex={0}>
            {first.label}
          </span>
        </Tooltip>
      )}
      {keys.length > 1 && (
        <Tooltip content={keys.slice(1).map((k) => info(k).label).join(', ')}>
          <span class="b-tag" tabIndex={0}>
            +{keys.length - 1}
          </span>
        </Tooltip>
      )}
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
  return (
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

function Status(props: { t: Track }) {
  const { t } = props;
  const s = statusOf(t);
  const show = (glyph: keyof typeof GLYPHS, label: string, after?: string, tone?: 'danger' | 'muted') => (
    <span class="mz-status" data-tone={tone}>
      <svg viewBox="0 0 12 12" aria-hidden="true">
        {GLYPHS[glyph]}
      </svg>
      {label}
      {after && <span class="after">{after}</span>}
      {t.left_alone && !t.masterz && (
        <Tooltip content={t.left_alone}>
          <button type="button" class="mz-info" aria-label="Why" onClick={(e) => e.stopPropagation()}>
            i
          </button>
        </Tooltip>
      )}
    </span>
  );
  if (s === 'missing') return show('miss', 'File missing', undefined, 'danger');
  if (s === 'unmeasured') return show('na', 'Not analysed', undefined, 'muted');
  if (s === 'mastered' && !t.masterz) return show('ok', 'Left as is');
  if (s === 'mastered') return show('ok', 'Mastered', dB(t.masterz!.lufs_after - t.masterz!.lufs_before));
  if (s === 'redownload') return show('redl', 'Re-download', undefined, 'danger');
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
 * Clickable tag (BeastUI #10) and hover card (#12): built here until they ship. */
function OtherCrates(props: { others: string[]; onOpen: (name: string) => void }) {
  const [open, setOpen] = useState(false);
  const timer = useRef<number>(0);
  const later = (v: boolean, ms: number) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setOpen(v), ms);
  };
  const n = props.others.length;
  return (
    <span class="mz-also-wrap" onPointerEnter={(e) => e.pointerType === 'mouse' && later(true, 0)} onPointerLeave={() => later(false, 0)}>
      <Popover
        open={open}
        onOpenChange={setOpen}
        label="Also in"
        trigger={
          <button type="button" class="mz-cratetag" aria-label={`Also in ${n} other crate${n > 1 ? 's' : ''}`} onClick={(e) => e.stopPropagation()}>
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
      </Popover>
    </span>
  );
}

const STATUS_ORDER = ['todo', 'redownload', 'mastered', 'fine', 'unmeasured', 'missing'];
const VERDICTS = ['bring-up', 'turn-down', 'in-range', 'loud'];
const num = (a: number | undefined, b: number | undefined) => (a ?? -100) - (b ?? -100);
// Lossless (no bitrate) above every bitrate; unknown below
const kbps = (t: Track) => (t.bitrate_kbps === null ? 10000 : (t.bitrate_kbps ?? -1));
const statusRank = (t: Track) => STATUS_ORDER.indexOf(statusOf(t)) * 100 + (t.verdict ? VERDICTS.indexOf(t.verdict) : 0);
const COMPARE = {
  name: (a: Track, b: Track) => compareText(a.name, b.name),
  file: (a: Track, b: Track) => kbps(a) - kbps(b),
  lufs: (a: Track, b: Track) => num(a.lufs, b.lufs),
  plr: (a: Track, b: Track) => num(a.plr, b.plr),
  status: (a: Track, b: Track) => statusRank(a) - statusRank(b),
};

const COLUMNS = 9;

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
  canReplace: boolean; // not in the hosted demo (it needs a file from the visitor's disk)
  onOpenCrate: (name: string) => void;
}) {
  const { settings, selected } = props;
  // Other crates: not this one, nor its subcrates (a parent crate shows them all)
  const others = (t: Track) => t.crates.filter((c) => c !== props.crate && !c.startsWith(`${props.crate}%%`));
  // Click: ascending, again: descending, again: back to the crate's order.
  const sort = useSort(props.tracks, { ...COMPARE, crates: (a: Track, b: Track) => others(a).length - others(b).length });
  const tracks = sort.rows;
  // One panel under a row at a time: listening or replacing.
  const [panel, setPanel] = useState<{ path: string; what: 'listen' | 'replace' } | null>(null);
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
    <table class="b-table mz-tracks">
      <thead>
        <tr>
          <th data-select>
            <Checkbox checked={allChecked} indeterminate={someChecked && !allChecked} onChange={() => props.onToggleAll(!allChecked)} aria-label="Select all" />
          </th>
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
            Loudness
          </SortHeader>
          <th>
            <span class="mz-hidden">Loudness line</span>
          </th>
          <SortHeader column="plr" sort={sort} align="end">
            Punch
          </SortHeader>
          <SortHeader column="status" sort={sort}>
            Status
          </SortHeader>
          <th>
            <span class="mz-hidden">Replace</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {tracks.map((t) => {
          const s = statusOf(t);
          const open = panel?.path === t.path && panel.what === 'listen';
          const replacing = panel?.path === t.path && panel.what === 'replace';
          const also = others(t);
          const toggleListen = () => t.exists && setPanel(open ? null : { path: t.path, what: 'listen' });
          return (
            <Fragment key={t.path}>
              <tr
                data-selected={selected.has(t.path) || undefined}
                data-open={open || replacing || undefined}
                data-clickable={t.exists || undefined}
                data-missing={!t.exists || undefined}
                onClick={toggleListen}
              >
                <td
                  data-select
                  onClick={(e) => {
                    e.stopPropagation(); // the checkbox's cell selects, the rest of the row opens the player
                    if (e.target === e.currentTarget) props.onToggle(t.path);
                  }}
                >
                  <Checkbox checked={selected.has(t.path)} onChange={() => props.onToggle(t.path)} aria-label={`Select ${t.name}`} />
                </td>
                <td data-grow title={t.path}>
                  <div class="mz-name">
                    <button
                      type="button"
                      class="b-table-open"
                      aria-expanded={open}
                      disabled={!t.exists}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleListen();
                      }}
                    >
                      {t.name}
                    </button>
                  </div>
                </td>
                <td>
                  {also.length > 0 && <OtherCrates others={also} onOpen={props.onOpenCrate} />}
                  {t.waiting_for.length > 0 && t.crates.length === 0 && (
                    <span class="mz-waiting" title={`Goes into ${t.waiting_for.map(crateLabel).join(', ')} once Serato is closed`}>
                      when Serato closes
                    </span>
                  )}
                </td>
                <td>
                  <FileTags t={t} />
                </td>
                <td data-align="end" class="mz-num">
                  {t.lufs !== undefined ? t.lufs.toFixed(1) : '·'}
                </td>
                <td>
                  <Meter t={t} settings={settings} />
                </td>
                <td data-align="end" class="mz-num">
                  {t.plr !== undefined ? t.plr.toFixed(1) : '·'}
                </td>
                <td>
                  <Status t={t} />
                </td>
                <td data-align="end">
                  {props.canReplace && t.exists && REPLACEABLE.includes(t.format) && (
                    // Always there on a track to re-download; on hover on the others (any MP3 can get a better copy)
                    <Button
                      variant={s === 'redownload' ? 'danger' : 'quiet'}
                      class={s === 'redownload' ? undefined : 'mz-on-hover'}
                      aria-expanded={replacing}
                      aria-label={`Replace ${t.name} with a better copy`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setPanel(replacing ? null : { path: t.path, what: 'replace' });
                      }}
                    >
                      Replace
                    </Button>
                  )}
                </td>
              </tr>
              {(open || replacing) && (
                <tr data-detail>
                  <td colSpan={COLUMNS}>
                    {open ? (
                      <Player track={t} />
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
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
