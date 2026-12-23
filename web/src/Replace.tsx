// Replace a track by a better copy: drop the file, Masterz checks it lines up with the old one, then replace. Built like
// the player (RowParts.tsx): what it is and what to do, the drop zone, the results in cells (owner, 2026-12-23).
import { Button, Progress } from '@beastui/preact';
import { useState } from 'preact/hooks';
import type { ReplaceCheck, Track } from './api.ts';
import { api } from './api.ts';
import { whyBad } from './Quality.tsx';
import { type Figure, Figures, RowHead } from './RowParts.tsx';
import { fig } from './verdict.ts';

const KEPT = 'The old file stays in the backup folder: Undo replace puts it back.';

export function ReplacePanel(props: { track: Track; canWrite: boolean; why: string; onReplace: (id: string, filename: string, repair: boolean) => void; onClose: () => void }) {
  const { track } = props;
  const [over, setOver] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ReplaceCheck | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setFile(null);
    setResult(null);
    setError(null);
  };
  const take = async (f: File | undefined) => {
    if (!f) return;
    reset();
    setFile(f);
    try {
      setResult(await api.checkReplace(track.path, f));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const cancel = (
    <Button variant="quiet" onClick={props.onClose} data-test-replace-cancel>
      Cancel
    </Button>
  );
  const another = (
    <Button onClick={reset} data-test-replace-another>
      Try another file
    </Button>
  );

  if (file && !result && !error)
    return (
      <div class="mz-open" data-test-replace="checking" aria-busy="true">
        <RowHead title="Checking the new copy" text="Same track, same edit, better quality? Nothing is written yet.">
          {cancel}
        </RowHead>
        <div class="mz-drop" data-checking>
          <span>{file.name}</span>
          <Progress size="thin" aria-label="Checking the new copy" />
        </div>
        <Figures items={['Quality', 'Treble up to', 'Timing', 'Then'].map((name) => ({ name, value: <span class="b-skeleton">MP3 192k → 320k</span> }))} />
      </div>
    );

  if (error || (result && !result.ok))
    return (
      <div class="mz-open" data-test-replace="refused">
        <RowHead danger title={`Can't replace: ${error ?? result!.problem}`} text={`${file!.name}. Nothing was changed.`}>
          {cancel}
          {another}
        </RowHead>
        {result?.quality && <Figures items={compare(track, result)} />}
      </div>
    );

  if (result) {
    const { better, sameQuality } = judge(track, result);
    const masters = better && (result.verdict === 'bring-up' || result.verdict === 'turn-down');
    const timing = diagnose(result);
    const how = result.lossless ? 'Kept as it is, no re-encoding.' : 'Written as MP3 320k.';
    return (
      <div class="mz-open" data-test-replace="checked">
        <RowHead
          danger={!better && !sameQuality}
          title={
            better
              ? result.needs_ok
                ? 'Better copy, but it needs a repair'
                : 'Better copy, and it lines up'
              : sameQuality
                ? 'Same quality as the old file'
                : `Not a better copy: ${whyBad(result.flags)}`
          }
          text={`${how} ${KEPT}`}
        >
          {cancel}
          {!better && another}
          {/* A secondary button: the only filled button on screen is Master */}
          <Button
            disabled={!props.canWrite}
            title={props.canWrite ? undefined : props.why}
            onClick={() => props.onReplace(result.id!, file!.name, result.needs_ok)}
            data-test-replace-apply
          >
            {result.needs_ok ? (masters ? 'Repair, replace and master' : 'Repair and replace') : !better ? 'Replace anyway' : masters ? 'Replace and master' : 'Replace'}
          </Button>
        </RowHead>
        {timing.issues.length > 0 && (
          <div class="mz-diagnosis" data-test-replace-diagnosis>
            {timing.issues.map((i) => (
              <p key={i}>{i}</p>
            ))}
            <p>
              <strong>Repair:</strong> {timing.fixes.join(' ')}
            </p>
          </div>
        )}
        <Figures items={compare(track, result)} />
      </div>
    );
  }

  return (
    <div class="mz-open" data-test-replace="drop">
      <RowHead title="Replace with a better copy" text="Same track, same edit. Its cues, beatgrid, play count and crates stay.">
        {cancel}
      </RowHead>
      <label
        class="mz-drop"
        data-over={over || undefined}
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
        <input type="file" accept="audio/*,.mp3,.flac,.wav,.aif,.aiff" class="mz-hidden" onChange={(e) => take(e.currentTarget.files?.[0])} data-test-replace-file />
        <span>Drop the file here, or click to pick it</span>
        <span class="mz-muted">MP3, WAV, AIFF or FLAC</span>
      </label>
    </div>
  );
}

/** Is the new copy better than the old file, or as good? */
function judge(t: Track, r: ReplaceCheck) {
  const sameQuality = !r.redownload && !t.redownload && t.cutoff_khz !== undefined && Math.abs(r.new.cutoff_khz - t.cutoff_khz) < 0.5;
  return { sameQuality, better: !r.redownload && !sameQuality };
}

/** The old file → the new copy, in cells: is it better, does it line up, what mastering does next. */
function compare(t: Track, r: ReplaceCheck): Figure[] {
  const about = `${fig(r.new.lufs)} → about ${fig(r.new.lufs + r.gain_db)} LUFS`;
  const holes = r.holes.length;
  const timing =
    r.timing === 'speed'
      ? `${Math.abs((r.speed_ratio - 1) * 100).toFixed(3)}% off speed`
      : holes
        ? `${holes} ${holes > 1 ? 'skips' : 'skip'}, ${fig(r.holes.reduce((s, h) => s + Math.abs(h.ms), 0), 0)} ms`
        : Math.abs(r.start_s) > 2
          ? `${fig(Math.abs(r.start_s))} s ${r.start_s > 0 ? 'missing' : 'extra'} at the start`
          : Math.abs(r.lag_ms) >= 1
            ? `${fig(Math.abs(r.lag_ms), 0)} ms shift, lined up`
            : 'Lines up';
  return [
    { name: 'Quality', value: `${t.quality ?? t.format.toUpperCase()} → ${r.quality}`, tone: r.flags.includes('low-bitrate') ? 'danger' : undefined },
    {
      name: 'Treble up to',
      value: t.cutoff_khz === undefined ? `${fig(r.new.cutoff_khz)} kHz` : `${fig(t.cutoff_khz)} → ${fig(r.new.cutoff_khz)} kHz`,
      tone: r.flags.includes('fake-quality') ? 'danger' : undefined,
    },
    r.ok ? { name: 'Timing', value: timing, tone: r.needs_ok ? 'danger' : undefined } : { name: 'Length', value: `${at(r.old_duration_s)} → ${at(r.new_duration_s)}` },
    {
      name: 'Then',
      value: !r.ok ? 'Nothing' : r.redownload ? 'Not mastered' : r.verdict === 'bring-up' || r.verdict === 'turn-down' ? about : `${fig(r.new.lufs)} LUFS, nothing to do`,
    },
  ];
}

const at = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

/** What's wrong with how the new copy lines up with the old one, and the repair proposed (accepted with the button). */
function diagnose(r: ReplaceCheck) {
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
  return { issues, fixes };
}
