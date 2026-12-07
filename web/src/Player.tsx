// Listen to a 45 s excerpt of a track, on its waveform. Mastered tracks: switch Before (the backup) / After.
// Laid out in two parts on a lighter ground (owner, 2026-12-07, option A): controls and waveform with its times, then the
// track's figures the row doesn't show (true peak, real treble).
// Trackpad: pinch to zoom around the pointer, two-finger swipe to move along the track.
import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { Button, SegmentedControl } from '@beastui/preact';
import type { Track } from './api.ts';

type Wave = { duration: number; min: number[]; max: number[]; suggested_start: number; excerpt: number };
type Source = 'current' | 'before';

const url = (kind: 'waveform' | 'audio', path: string, source: Source) =>
  `/api/${kind}?path=${encodeURIComponent(path)}&source=${source}`;

const MIN_SPAN = 4; // seconds: the closest zoom

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

export function Player(props: { track: Track; actions?: ComponentChildren }) {
  const { track } = props;
  const canCompare = !!track.masterz && track.has_backup;
  const [source, setSource] = useState<Source>('current');
  const [waves, setWaves] = useState<Partial<Record<Source, Wave>>>({});
  const [start, setStart] = useState<number | null>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
        .catch((e) => setError(e.message));
    }
    return () => audio.current?.pause();
  }, [track.path]);

  const wave = waves[source] ?? waves.current;
  const excerpt = wave?.excerpt ?? 45;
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
    a.play().catch((e) => setError(e.message));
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

  const W = 800;
  const H = 64;
  const x = (sec: number) => ((sec - a0) / (b0 - a0 || 1)) * W;

  // The buckets in view, merged so at most ~W bars are drawn.
  const bars: { x: number; top: number; bottom: number }[] = [];
  if (wave) {
    const n = wave.max.length;
    const i0 = Math.floor((a0 / duration) * n);
    const i1 = Math.min(n, Math.ceil((b0 / duration) * n));
    const step = Math.max(1, Math.ceil((i1 - i0) / W));
    for (let i = i0; i < i1; i += step) {
      let mx = -1;
      let mn = 1;
      for (let j = i; j < Math.min(i + step, i1); j++) {
        mx = Math.max(mx, wave.max[j]);
        mn = Math.min(mn, wave.min[j]);
      }
      const top = H / 2 - Math.min(1, mx) * (H / 2);
      const bottom = H / 2 - Math.max(-1, mn) * (H / 2);
      bars.push({ x: x((i / n) * duration), top, bottom: Math.max(bottom, top + 0.5) });
    }
  }

  return (
    <div class="mz-player">
      <audio
        ref={audio}
        src={url('audio', track.path, 'current')}
        preload="metadata"
        onTimeUpdate={onTime}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />
      <div class="mz-player-controls">
        <Button onClick={() => (playing ? audio.current!.pause() : play())} disabled={!wave}>
          {playing ? 'Pause' : 'Play excerpt'}
        </Button>
        {canCompare && (
          <SegmentedControl
            label="Version"
            value={source}
            onChange={(v) => v !== source && switchTo(v)}
            options={[
              { value: 'before', label: 'Before' },
              { value: 'current', label: 'After' },
            ]}
          />
        )}
        <span class="mz-muted">
          {wave
            ? `${clock(from)} – ${clock(Math.min(from + excerpt, wave.duration))} · click to move it, pinch to zoom`
            : 'Loading…'}
        </span>
        {view && (
          <Button variant="link" onClick={() => setView(null)}>
            Whole track ({clock(a0)} – {clock(b0)} shown)
          </Button>
        )}
        {error && <span class="b-field__error">{error}</span>}
        <span class="grow" />
        {props.actions}
      </div>
      {!wave && !error && (
        // The waveform's place, at its size, while it loads: nothing pops in (owner, 2026-12-07)
        <div aria-busy="true">
          <div class="b-skeleton mz-wave mz-wave-skeleton" data-shape="block" aria-hidden="true" />
          <div class="mz-wave-times" aria-hidden="true">
            <span class="b-skeleton">0:00</span>
            <span class="b-skeleton">0:00</span>
          </div>
        </div>
      )}
      {wave && (
        <>
        <svg ref={svg} class="mz-wave" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" onClick={pick} role="img" aria-label="Waveform">
          <rect x={x(from)} y={0} width={x(from + excerpt) - x(from)} height={H} class="mz-wave-excerpt" />
          {bars.map((b, i) => (
            <line key={i} x1={b.x} x2={b.x} y1={b.top} y2={b.bottom} class="mz-wave-bar" />
          ))}
          <line x1={x(time)} x2={x(time)} y1={0} y2={H} class="mz-wave-head" />
        </svg>
        <div class="mz-wave-times" aria-hidden="true">
          <span>{clock(a0)}</span>
          <span>{clock(b0)}</span>
        </div>
        </>
      )}
      <Figures track={track} />
    </div>
  );
}

// A number with a real minus sign; `signed`: a plus too (a peak above 0 dBTP is the point)
const fig = (x: number, digits = 1, signed = false) => (x < 0 ? '−' : signed && x > 0 ? '+' : '') + Math.abs(x).toFixed(digits);

/** The track's measures, under the waveform: loudness (before → after once mastered), true peak, punch, real treble. */
function Figures(props: { track: Track }) {
  const t = props.track;
  if (t.lufs === undefined) return null;
  const items: [string, string][] = [
    ['Loudness', t.masterz ? `${fig(t.masterz.lufs_before)} → ${fig(t.masterz.lufs_after)} LUFS` : `${fig(t.lufs)} LUFS`],
  ];
  if (t.true_peak !== undefined) items.push(['Peak', `${fig(t.true_peak, 1, true)} dBTP`]);
  if (t.plr !== undefined) items.push(['Punch', `${fig(t.plr)} dB`]);
  if (t.cutoff_khz !== undefined) items.push(['Treble up to', `${fig(t.cutoff_khz)} kHz`]);
  return (
    <dl class="mz-figures">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
