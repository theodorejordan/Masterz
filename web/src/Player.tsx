// Listen to a 30 s excerpt of a track, on its waveform. Mastered tracks: switch Before (the backup) / After.
// Three parts (owner, 2026-12-23): play and what the track is, with its actions; the waveform, coloured by its lows, mids
// and highs; the figures in cells.
// Trackpad: pinch to zoom around the pointer, two-finger swipe to move along the track.
import type { ComponentChildren } from 'preact';
import { useEffect, useId, useMemo, useRef, useState } from 'preact/hooks';
import { Button, Tooltip } from '@beastui/preact';
import type { Settings, Track } from './api.ts';
import { Figures, RowHead } from './RowParts.tsx';
import { fig, inRange, verdictOf } from './verdict.ts';

type Wave = { duration: number; low: number[]; mid: number[]; high: number[]; suggested_start: number; excerpt: number };
type Source = 'current' | 'before';

const url = (kind: 'waveform' | 'audio', path: string, source: Source) =>
  `/api/${kind}?path=${encodeURIComponent(path)}&source=${source}`;

const MIN_SPAN = 4; // seconds: the closest zoom

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

export function Player(props: { track: Track; settings: Settings; actions?: ComponentChildren }) {
  const { track, settings } = props;
  const canCompare = !!track.masterz && track.has_backup;
  const [source, setSource] = useState<Source>('current');
  const [waves, setWaves] = useState<Partial<Record<Source, Wave>>>({});
  const [start, setStart] = useState<number | null>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState(false); // the audio can't be decoded
  const audio = useRef<HTMLAudioElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [view, setView] = useState<[number, number] | null>(null); // seconds shown, null = the whole track

  useEffect(() => {
    const sources: Source[] = canCompare ? ['current', 'before'] : ['current'];
    for (const s of sources) {
      fetch(url('waveform', track.path, s))
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`waveform: ${r.status}`))))
        .then((w: Wave) => {
          setWaves((prev) => ({ ...prev, [s]: w }));
          if (s === 'current') setStart((prev) => prev ?? w.suggested_start);
        })
        // Without the original's, Before keeps the current one: the track itself is fine
        .catch(() => s === 'current' && setError(true));
    }
    return () => audio.current?.pause();
  }, [track.path]);

  const wave = waves[source] ?? waves.current;
  const excerpt = wave?.excerpt ?? 30;
  const from = start ?? 0;

  const duration = wave?.duration ?? 0;
  const [a0, b0] = view ?? [0, duration];

  // Pinch (macOS sends it as a wheel event with ctrlKey) zooms; a sideways swipe pans. Non-passive, to stop the
  // page from zooming or scrolling instead.
  useEffect(() => {
    const el = svg.current;
    if (!el || !duration) return;
    const onWheel = (e: WheelEvent) => {
      const box = el.getBoundingClientRect();
      const span = b0 - a0;
      if (e.ctrlKey) {
        e.preventDefault();
        const at = a0 + ((e.clientX - box.left) / box.width) * span;
        const next = Math.min(duration, Math.max(MIN_SPAN, span * Math.exp(e.deltaY * 0.01)));
        let a = at - ((at - a0) / span) * next;
        a = Math.max(0, Math.min(a, duration - next));
        setView(next >= duration ? null : [a, a + next]);
      } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && view) {
        e.preventDefault();
        const shift = (e.deltaX / box.width) * span;
        const a = Math.max(0, Math.min(a0 + shift, duration - span));
        setView([a, a + span]);
      }
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [duration, a0, b0, view]);

  const play = () => {
    const a = audio.current!;
    if (a.currentTime < from || a.currentTime >= from + excerpt) a.currentTime = from;
    // (a quick pause also rejects: only a file the browser can't read is an error)
    a.play().catch((e) => e.name === 'NotSupportedError' && setError(true));
  };

  // Before ↔ After at the same moment: load the other file, seek, carry on playing.
  const switchTo = (next: Source) => {
    const a = audio.current!;
    const at = a.currentTime;
    const wasPlaying = !a.paused;
    setSource(next);
    a.src = url('audio', track.path, next);
    a.addEventListener(
      'loadedmetadata',
      () => {
        a.currentTime = at;
        if (wasPlaying) a.play();
      },
      { once: true },
    );
  };

  const onTime = () => {
    const a = audio.current!;
    setTime(a.currentTime);
    if (a.currentTime >= from + excerpt) {
      a.pause();
      a.currentTime = from;
    }
  };

  // Click on the waveform: the excerpt starts there.
  const pick = (e: MouseEvent) => {
    if (!wave) return;
    const box = (e.currentTarget as SVGElement).getBoundingClientRect();
    const at = a0 + ((e.clientX - box.left) / box.width) * (b0 - a0);
    const s = Math.max(0, Math.min(at, wave.duration - excerpt));
    setStart(s);
    const a = audio.current!;
    a.currentTime = s;
    setTime(s);
  };

  const x = (sec: number) => ((sec - a0) / (b0 - a0 || 1)) * W;

  const paths = useMemo(() => (wave ? drawBands(wave, a0, b0, from, excerpt) : null), [wave, a0, b0, from, excerpt]);

  // What it says follows what is heard: "0.6 dB louder" would be wrong over the original
  const said = error
    ? { title: "This file can't be read", text: 'It may be damaged or incomplete.' }
    : source === 'before'
      ? { title: 'Before mastering', text: "You're hearing the original." }
      : verdictOf(track, settings);

  return (
    <div class="mz-open" data-test-player>
      <audio
        ref={audio}
        src={url('audio', track.path, 'current')}
        preload="metadata"
        onTimeUpdate={onTime}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />
      <RowHead
        {...said}
        danger={error}
        lead={
          <>
            <button
              type="button"
              class="mz-play"
              aria-label={playing ? 'Pause' : 'Play the excerpt'}
              disabled={!wave || error}
              onClick={() => (playing ? audio.current!.pause() : play())}
              data-test-player-play
            >
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <path d={playing ? 'M3 2h4v12H3zM9 2h4v12H9z' : 'M4.5 2l9.5 6-9.5 6z'} />
              </svg>
            </button>
            {canCompare && <BeforeAfter value={source} onChange={switchTo} />}
          </>
        }
      >
        {view && (
          <Tooltip content="Whole track">
            <Button iconOnly aria-label="Whole track" onClick={() => setView(null)} data-test-player-whole-track>
              <svg class="b-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M2 12h20M7 7l-5 5 5 5M17 7l5 5-5 5" />
              </svg>
            </Button>
          </Tooltip>
        )}
        {props.actions}
      </RowHead>
      <div class="mz-wave-box" aria-busy={(!wave && !error) || undefined}>
        {error ? (
          <p class="mz-wave-none">No waveform: the audio can't be decoded.</p>
        ) : !paths ? (
          // The waveform's place, at its size, while it loads: nothing pops in (owner, 2026-12-07)
          <div class="b-skeleton mz-wave-skeleton" data-shape="block" aria-hidden="true" />
        ) : (
          <svg ref={svg} class="mz-wave" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" onClick={pick} role="img" aria-label="Waveform" data-test-player-waveform>
            <g data-out>
              {BANDS.map((b) => (
                <path key={b} data-band={b} d={paths[b].out} />
              ))}
            </g>
            {BANDS.map((b) => (
              <path key={b} data-band={b} d={paths[b].in} />
            ))}
            <path class="mz-wave-edge" d={`M${x(from)} 0V${H}M${x(from + excerpt)} 0V${H}`} />
            <path class="mz-wave-head" d={`M${x(Math.max(time, from))} 0V${H}`} />
          </svg>
        )}
      </div>
      <div class="mz-wave-times" aria-hidden="true">
        {wave && !error ? (
          <>
            <span>{clock(a0)}</span>
            <span>{clock(b0)}</span>
          </>
        ) : (
          <span>&nbsp;</span>
        )}
      </div>
      <Figures items={figures(track, settings)} />
    </div>
  );
}

const W = 1000;
const H = 92;
const BANDS = ['low', 'mid', 'high'] as const;
const BAND_HEIGHT = { low: 1, mid: 0.8, high: 0.9 }; // drawn over one another, the lows behind: a little lower, so they show

/** Each band as one line per ~pixel, split in what's in the excerpt and what's out of it. */
function drawBands(wave: Wave, a0: number, b0: number, from: number, excerpt: number) {
  const n = wave.low.length;
  const i0 = Math.floor((a0 / wave.duration) * n);
  const i1 = Math.min(n, Math.ceil((b0 / wave.duration) * n));
  const step = Math.max(1, Math.ceil((i1 - i0) / W));
  const draw = (band: (typeof BANDS)[number]) => {
    const out = { in: '', out: '' };
    for (let i = i0; i < i1; i += step) {
      const sec = (i / n) * wave.duration;
      let top = 0;
      for (let j = i; j < Math.min(i + step, i1); j++) top = Math.max(top, wave[band][j]);
      const h = Math.max(0.4, (top * BAND_HEIGHT[band] * H) / 2);
      const at = ((sec - a0) / (b0 - a0)) * W;
      out[sec >= from && sec < from + excerpt ? 'in' : 'out'] += `M${at.toFixed(1)} ${(H / 2 - h).toFixed(1)}V${(H / 2 + h).toFixed(1)}`;
    }
    return out;
  };
  return { low: draw('low'), mid: draw('mid'), high: draw('high') };
}

/** Before / After, round like Play next to it (owner, 2026-12-23). Native radios: arrow keys switch. */
function BeforeAfter(props: { value: Source; onChange: (v: Source) => void }) {
  const name = useId();
  const options: [Source, string][] = [
    ['before', 'Before'],
    ['current', 'After'],
  ];
  return (
    <div class="mz-ab" role="radiogroup" aria-label="Version" data-test-player-version>
      {options.map(([value, label]) => (
        <label key={value}>
          <input type="radio" name={name} value={value} checked={props.value === value} onChange={() => props.onChange(value)} />
          <span>{label}</span>
        </label>
      ))}
    </div>
  );
}

/** The track's measures: loudness (before → after once mastered), true peak, punch, real treble. In colour only what
 * says something: loudness out of the range, treble that stops early. */
function figures(t: Track, s: Settings) {
  if (t.lufs === undefined) return [];
  const now = t.masterz ? t.masterz.lufs_after : t.lufs;
  return [
    {
      name: 'Loudness',
      value: t.masterz ? `${fig(t.masterz.lufs_before)} → ${fig(now)} LUFS` : `${fig(now)} LUFS`,
      tone: inRange(now, s) ? undefined : ('signal' as const),
    },
    { name: 'Peak', value: t.true_peak === undefined ? '·' : `${fig(t.true_peak, 1, true)} dBTP` },
    { name: 'Punch', value: t.plr === undefined ? '·' : `${fig(t.plr)} dB` },
    {
      name: 'Treble up to',
      value: t.cutoff_khz === undefined ? '·' : `${fig(t.cutoff_khz)} kHz`,
      tone: t.flags?.includes('fake-quality') ? ('danger' as const) : undefined,
    },
  ];
}
