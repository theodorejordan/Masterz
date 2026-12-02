// The tracks of the chosen crate: file quality, loudness, what Masterz did or would do.
import { Fragment } from 'preact';
import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';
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
  const tag = (k: string) => {
    const info = k === 'replaced' ? REPLACED : FLAG_LABELS[k];
    return (
      <span key={k} class={info.warn ? 'tag tag-warn' : 'tag'} title={info.title}>
        {info.label}
      </span>
    );
  };
  return (
    <span class="tags">
      <span class="tag">{t.quality ?? t.format.toUpperCase()}</span>
      {keys.length > 0 && tag(keys[0])}
      {keys.length > 1 && (
        <span class="tag tag-more" tabIndex={0} onClick={(e) => e.stopPropagation()}>
          +{keys.length - 1}
          <span class="crates-tip tags-tip" role="tooltip">
            {keys.slice(1).map(tag)}
          </span>
        </span>
      )}
    </span>
  );
}

const fmt = (x: number) => (x > 0 ? `+${x.toFixed(1)}` : x.toFixed(1));

/** Loudness on a line from −18 to −6 LUFS: the target range (box), where the track is or was (hollow dot),
 * where it goes (dashed) or went (filled dot, solid line). */
export function LoudnessLine(props: { from: number; to: number | null; done: boolean; target: number; tolerance: number }) {
  const { from, to, done } = props;
  const W = 132;
  const x = (lufs: number) => 4 + ((Math.min(-6, Math.max(-18, lufs)) + 18) / 12) * (W - 8);
  const lo = x(props.target - props.tolerance);
  const hi = x(props.target + props.tolerance);
  return (
    <svg class="meter" viewBox={`0 0 ${W} 16`} width={W} height={16} role="img" aria-label={`${from} LUFS`}>
      <line x1={4} x2={W - 4} y1={8} y2={8} class="meter-axis" />
      <rect x={lo} y={3} width={hi - lo} height={10} rx={2} class="meter-target" />
      {to !== null && <line x1={x(from)} x2={x(to)} y1={8} y2={8} class={done ? 'meter-move done' : 'meter-move'} />}
      <circle cx={x(from)} cy={8} r={3.2} class="meter-from" />
      {to !== null && <circle cx={x(to)} cy={8} r={3.2} class={done ? 'meter-to done' : 'meter-to'} />}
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

function statusText(t: Track): ComponentChildren {
  const s = statusOf(t);
  if (s === 'missing') return 'File missing';
  if (s === 'unmeasured') return 'Not analysed yet';
  if (s === 'mastered' && !t.masterz) return 'Checked, left as is';
  if (s === 'mastered') {
    const m = t.masterz!;
    return (
      <>
        <span class="narrow-hide">Mastered: </span>
        {m.lufs_before.toFixed(1)} → {m.lufs_after.toFixed(1)}
      </>
    );
  }
  if (s === 'redownload') return 'Re-download';
  if (s === 'todo' && !MASTERABLE.includes(t.format)) return `${t.format.toUpperCase()} not handled yet`;
  if (t.verdict === 'bring-up') return 'Bring up';
  if (t.verdict === 'turn-down') return `Turn down ${fmt(t.gain_db!)} dB`;
  if (t.verdict === 'loud') return 'Loud, kept';
  return 'In range';
}

type SortKey = 'name' | 'file' | 'lufs' | 'plr' | 'status';
type Sort = { key: SortKey; dir: 1 | -1 } | null;

const STATUS_ORDER = ['todo', 'redownload', 'mastered', 'fine', 'unmeasured', 'missing'];

function sortValue(t: Track, key: SortKey): string | number {
  if (key === 'name') return t.name.toLowerCase();
  if (key === 'file') return t.bitrate_kbps === null ? 10000 : (t.bitrate_kbps ?? -1); // lossless first when descending
  if (key === 'lufs') return t.lufs ?? -100;
  if (key === 'plr') return t.plr ?? -100;
  return STATUS_ORDER.indexOf(statusOf(t)) * 100 + (t.verdict ? ['bring-up', 'turn-down', 'in-range', 'loud'].indexOf(t.verdict) : 0);
}

export function Tracks(props: {
  tracks: Track[];
  settings: Settings;
  selected: Set<string>;
  onToggle: (path: string) => void;
  onToggleAll: (all: boolean) => void;
  canWrite: boolean; // Serato closed and no job running
  why: string; // why not, when it can't
  onReplace: (path: string, id: string, filename: string, repair: boolean) => void;
  onOpenCrate: (name: string) => void;
}) {
  const { settings, selected } = props;
  const [sort, setSort] = useState<Sort>(null);
  // One panel under a row at a time: listening or replacing.
  const [panel, setPanel] = useState<{ path: string; what: 'listen' | 'replace' } | null>(null);
  const tracks = sort
    ? [...props.tracks].sort((a, b) => {
        const va = sortValue(a, sort.key);
        const vb = sortValue(b, sort.key);
        return (va < vb ? -1 : va > vb ? 1 : 0) * sort.dir;
      })
    : props.tracks;
  // Click: ascending, again: descending, again: back to the crate's order.
  const header = (key: SortKey, label: ComponentChildren, cls = '', title = '') => {
    const dir = sort?.key === key ? sort.dir : 0;
    const next = () => setSort(dir === 0 ? { key, dir: 1 } : dir === 1 ? { key, dir: -1 } : null);
    return (
      <th class={cls} title={title} aria-sort={dir === 1 ? 'ascending' : dir === -1 ? 'descending' : 'none'}>
        <button class="th-sort" onClick={next}>
          {label}
          <span class="sort-mark" aria-hidden="true">{dir === 1 ? '↑' : dir === -1 ? '↓' : ''}</span>
        </button>
      </th>
    );
  };
  const someChecked = tracks.some((t) => selected.has(t.path));
  const allChecked = tracks.length > 0 && tracks.every((t) => selected.has(t.path));
  if (tracks.length === 0) return <p class="caption empty">No tracks here.</p>;
  return (
    <table class="tracks">
      <thead>
        <tr>
          <th class="col-check">
            <input
              type="checkbox"
              checked={allChecked}
              ref={(el) => {
                if (el) el.indeterminate = someChecked && !allChecked;
              }}
              onChange={() => props.onToggleAll(!allChecked)}
              aria-label="Select all"
            />
          </th>
          <th class="col-listen">
            <span class="visually-hidden">Listen</span>
          </th>
          {header('name', 'Track')}
          <th class="col-crates">
            <span class="visually-hidden">Crates</span>
          </th>
          {header('file', 'File', '', 'File quality: format and bitrate')}
          {header(
            'lufs',
            <>
              <span class="narrow-hide">Loudness</span>
              <span class="narrow-show">LUFS</span>
            </>,
            'col-num',
            'How loud the track feels on average, in LUFS',
          )}
          <th class="col-meter">
            <span class="visually-hidden">Loudness line</span>
          </th>
          {header('plr', 'Punch', 'col-num', 'Room between the peaks and the average level, in dB: higher = punchier')}
          {header('status', 'Status')}
        </tr>
      </thead>
      <tbody>
        {tracks.map((t) => {
          const s = statusOf(t);
          const open = panel?.path === t.path && panel.what === 'listen';
          const replacing = panel?.path === t.path && panel.what === 'replace';
          return (
            <Fragment key={t.path}>
            <tr
              class={`row-${s}`}
              aria-selected={selected.has(t.path)}
              onClick={() => t.exists && setPanel(open ? null : { path: t.path, what: 'listen' })}
            >
              <td
                class="col-check"
                onClick={(e) => {
                  e.stopPropagation(); // the checkbox's cell selects, the rest of the row opens the player
                  if (e.target === e.currentTarget) props.onToggle(t.path);
                }}
              >
                <input
                  type="checkbox"
                  checked={selected.has(t.path)}
                  onClick={(e) => e.stopPropagation()}
                  onChange={() => props.onToggle(t.path)}
                  aria-label={`Select ${t.name}`}
                />
              </td>
              <td class="col-listen">
                {t.exists && (
                  <button
                    class="listen"
                    aria-expanded={open}
                    aria-label={`Listen to ${t.name}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setPanel(open ? null : { path: t.path, what: 'listen' });
                    }}
                  >
                    <svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
                      <path d="M1.5 3 L5 7 L8.5 3" fill="none" stroke="currentColor" stroke-width="1.3" />
                    </svg>
                  </button>
                )}
              </td>
              <td class="col-name" title={t.path}>
                {t.name}
              </td>
              <td class="col-crates">
                {t.waiting_for.length > 0 && t.crates.length === 0 && (
                  <span class="waiting" title={`Goes into ${t.waiting_for.map((c) => c.split('%%').join(' / ')).join(', ')} once Serato is closed`}>
                    when Serato closes
                  </span>
                )}
                {t.crates.length > 0 && (
                  <span class="crates" tabIndex={0} onClick={(e) => e.stopPropagation()}>
                    {t.crates.length}
                    <span class="crates-word"> {t.crates.length === 1 ? 'crate' : 'crates'}</span>
                    <span class="crates-tip" role="tooltip">
                      {t.crates.map((c) => (
                        <button key={c} class="crates-link" onClick={() => props.onOpenCrate(c)}>
                          {c.split('%%').join(' / ')}
                        </button>
                      ))}
                    </span>
                  </span>
                )}
              </td>
              <td class="col-file">
                <FileTags t={t} />
              </td>
              <td class="col-num">{t.lufs !== undefined ? t.lufs.toFixed(1) : '·'}</td>
              <td class="col-meter">
                <Meter t={t} settings={settings} />
              </td>
              <td class="col-num">{t.plr !== undefined ? t.plr.toFixed(1) : '·'}</td>
              <td class={`col-status status-${s}`}>
                <span class="status-cell">
                <span class="status-text">
                {statusText(t)}
                {t.left_alone && !t.masterz && (
                  <span class="info" tabIndex={0} aria-label={t.left_alone} onClick={(e) => e.stopPropagation()}>
                    i<span class="info-tip" role="tooltip">{t.left_alone}</span>
                  </span>
                )}
                </span>
                {t.exists && REPLACEABLE.includes(t.format) && (
                  <button
                    class={s === 'redownload' ? 'replace-btn shown' : 'replace-btn'}
                    aria-expanded={replacing}
                    aria-label={`Replace ${t.name} with a better copy`}
                    title="Replace with a better copy"
                    onClick={(e) => {
                      e.stopPropagation();
                      setPanel(replacing ? null : { path: t.path, what: 'replace' });
                    }}
                  >
                    <span class="replace-label">Replace</span>
                    <svg class="replace-icon" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
                      <path d="M2 4 H10 M7.5 1.5 L10 4 L7.5 6.5 M10 8 H2 M4.5 5.5 L2 8 L4.5 10.5" fill="none" stroke="currentColor" stroke-width="1.2" />
                    </svg>
                  </button>
                )}
                </span>
              </td>
            </tr>
            {open && (
              <tr class="row-player">
                <td colSpan={9}>
                  <Player track={t} />
                </td>
              </tr>
            )}
            {replacing && (
              <tr class="row-player">
                <td colSpan={9}>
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
