// Replace a track by a better copy: drop the file, Masterz checks it lines up with the old one, then replace.
import { Button } from '@beastui/preact';
import { useState } from 'preact/hooks';
import type { ReplaceCheck, Track } from './api.ts';
import { api } from './api.ts';
import { QualityText, whyBad } from './Quality.tsx';

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

export function ReplacePanel(props: { track: Track; canWrite: boolean; why: string; onReplace: (id: string, filename: string, repair: boolean) => void; onClose: () => void }) {
  const { track } = props;
  const [over, setOver] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ReplaceCheck | null>(null);
  const [error, setError] = useState<string | null>(null);

  const take = async (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    setResult(null);
    setError(null);
    try {
      setResult(await api.checkReplace(track.path, f));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const checking = file && !result && !error;

  return (
    <div class="mz-replace" onClick={(e) => e.stopPropagation()}>
      <label
        class={over ? 'mz-drop mz-drop-over' : 'mz-drop'}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          take(e.dataTransfer?.files[0]);
        }}
      >
        <input type="file" accept="audio/*,.mp3,.flac,.m4a,.wav,.aif,.aiff" class="mz-hidden" onChange={(e) => take(e.currentTarget.files?.[0])} />
        {checking ? (
          <span>checking {file!.name}…</span>
        ) : (
          <span>
            Drop the better copy of <strong>{track.name}</strong> here, or click to pick it
          </span>
        )}
        <span class="mz-muted">Same track, same edit. Its cues, beatgrid, play count and crates stay.</span>
      </label>

      {error && <p class="b-field__error">{error}</p>}
      {result && !result.ok && !result.quality && (
        <p class="b-field__error">
          {file?.name}: {result.problem}. Nothing was changed.
        </p>
      )}
      {result && !result.ok && result.quality && (
        <div class="mz-verdict">
          <p class="mz-verdict-label">Quality</p>
          <p>
            <QualityText quality={track.quality ?? track.format.toUpperCase()} flags={track.flags ?? []} cutoff={track.cutoff_khz} redownload={track.redownload} />
            <span class="mz-arrow"> → </span>
            <QualityText quality={result.quality} flags={result.flags} cutoff={result.new.cutoff_khz} redownload={result.redownload} />
          </p>
          <p class="mz-verdict-label">Replace</p>
          <p class="mz-verdict-main mz-danger">✗ Can't replace: {result.problem}. Nothing was changed.</p>
        </div>
      )}
      {result?.ok && <Verdict track={track} result={result} canWrite={props.canWrite} why={props.why}
        onReplace={() => props.onReplace(result.id!, file!.name, result.needs_ok)} onClose={props.onClose} />}
    </div>
  );
}

/** The check, most important first: is the copy better, does it line up, what mastering does next. */
function Verdict(props: { track: Track; result: ReplaceCheck; canWrite: boolean; why: string; onReplace: () => void; onClose: () => void }) {
  const { track: t, result: r } = props;
  const oldBad = !!t.redownload;
  const sameQuality = !r.redownload && !oldBad && t.cutoff_khz !== undefined && Math.abs(r.new.cutoff_khz - t.cutoff_khz) < 0.5;
  const better = !r.redownload && !sameQuality;
  const after = r.new.lufs + r.gain_db;
  const then = r.redownload
    ? 'Not mastered (bad copy)'
    : r.verdict === 'bring-up'
      ? `Mastered: ${r.new.lufs.toFixed(1)} → about ${after.toFixed(1)} LUFS`
      : r.verdict === 'turn-down'
        ? `Turned down: ${r.new.lufs.toFixed(1)} → about ${after.toFixed(1)} LUFS`
        : `${r.new.lufs.toFixed(1)} LUFS: nothing to do`;
  return (
    <div class="mz-verdict">
      <p class="mz-verdict-label">Quality</p>
      <div>
        <p>
          <QualityText quality={t.quality ?? t.format.toUpperCase()} flags={t.flags ?? []} cutoff={t.cutoff_khz} redownload={t.redownload} />
          <span class="mz-arrow"> → </span>
          <QualityText quality={r.quality} flags={r.flags} cutoff={r.new.cutoff_khz} redownload={r.redownload} />
        </p>
        <p class={better ? 'mz-verdict-main' : sameQuality ? 'mz-verdict-main' : 'mz-verdict-main mz-danger'}>
          {better ? '✓ Better copy' : sameQuality ? '= Same quality as the old file' : `✗ Not better: ${whyBad(r.flags)}. Look for another one.`}
        </p>
      </div>
      <p class="mz-verdict-label">Timing</p>
      <TimingText r={r} format={t.format} />
      <p class="mz-verdict-label">Then</p>
      <p>{then}</p>
      <div class="mz-verdict-actions">
        {/* Replace and master is a secondary button: the only filled button on screen is Master */}
        <Button disabled={!props.canWrite} title={props.canWrite ? undefined : props.why} onClick={props.onReplace}>
          {(r.needs_ok ? 'Repair and replace' : better ? 'Replace' : 'Replace anyway') +
            (better && !r.redownload && (r.verdict === 'bring-up' || r.verdict === 'turn-down') ? ' and master' : '')}
        </Button>
        <Button variant="quiet" onClick={props.onClose}>
          Cancel
        </Button>
        <span class="mz-muted">The old file stays in the backup folder; Undo puts it back.</span>
      </div>
    </div>
  );
}

const at = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

/** How the new copy lines up with the old one: what's wrong with it, and the repair proposed (accepted with the button). */
function TimingText(props: { r: ReplaceCheck; format: string }) {
  const { r, format } = props;
  const how = r.lossless ? 'kept as is, no re-encode' : format === 'mp3' ? 'written as MP3 320k' : `written as ${format === 'wav' ? 'WAV' : 'AIFF'}`;
  const issues: string[] = [];
  const fixes: string[] = [];
  if (r.timing === 'speed') {
    const pct = Math.abs((r.speed_ratio - 1) * 100);
    const slide = Math.abs(r.speed_ratio - 1) * r.old_duration_s * 1000;
    const cents = Math.abs(1200 * Math.log2(r.speed_ratio));
    issues.push(`It runs ${pct.toFixed(3)}% ${r.speed_ratio < 1 ? 'faster' : 'slower'} than the old file (ripped through another clock): your cues and beatgrid would slowly slide, by up to ${slide.toFixed(0)} ms at the end.`);
    fixes.push(`Stretch it by ${pct.toFixed(3)}% so it lines up everywhere (about ${cents.toFixed(2)} cents of pitch: inaudible).`);
  }
  const missing = r.holes.filter((h) => h.ms > 0);
  const extra = r.holes.filter((h) => h.ms < 0);
  if (missing.length) {
    const list = missing.map((h) => `${at(h.at_s)} (${h.ms.toFixed(0)} ms)`).join(', ');
    const total = missing.reduce((s, h) => s + h.ms, 0);
    issues.push(`The new copy is damaged: ${missing.length} small hole${missing.length > 1 ? 's' : ''} where audio is missing, at ${list}. You'd hear tiny skips, and the cues after them would be late.`);
    fixes.push(`Fill ${missing.length > 1 ? 'each hole' : 'the hole'} with the same moment from the old file (${total.toFixed(0)} ms in total, blended in), so it plays straight and the cues stay in place.`);
  }
  if (extra.length) {
    const list = extra.map((h) => `${at(h.at_s)} (${Math.abs(h.ms).toFixed(0)} ms)`).join(', ');
    issues.push(`The old file skips at ${list}: the new copy has that bit, the old one doesn't, so the cues after it are set on the skipped timing.`);
    fixes.push('Cut the same bit from the new copy so the cues stay in place (the skip stays, as in the old file).');
  }
  if (r.start_s > 2) {
    issues.push(`The new copy is missing the first ${r.start_s.toFixed(1)} s of the old one.`);
    fixes.push('Take that start from the old file.');
  } else if (r.start_s < -2) {
    issues.push(`The new copy has ${Math.abs(r.start_s).toFixed(1)} s more at the start than the old one.`);
    fixes.push('Cut it so it starts like the old one.');
  }
  const shiftText = Math.abs(r.lag_ms) >= 1 ? `lined up (${Math.abs(r.lag_ms).toFixed(0)} ms shift) · ` : '';
  if (!issues.length) {
    return (
      <p>
        ✓ Same track, same edit · {shiftText}
        {how}
      </p>
    );
  }
  return (
    <div class="mz-diagnosis">
      {issues.map((i) => (
        <p key={i} class="mz-danger">
          {i}
        </p>
      ))}
      <p class="mz-verdict-main">Repair proposed: {fixes.join(' ')}</p>
      <p class="mz-muted">
        Same track otherwise · {shiftText}
        {how}. Nothing is written until you accept.
      </p>
    </div>
  );
}
