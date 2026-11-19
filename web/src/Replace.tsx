// Replace a track by a better copy: drop the file, Masterz checks it lines up with the old one, then replace.
import { useState } from 'preact/hooks';
import type { ReplaceCheck, Track } from './api.ts';
import { api } from './api.ts';
import { QualityText, whyBad } from './Quality.tsx';

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

export function ReplacePanel(props: { track: Track; canWrite: boolean; why: string; onReplace: (id: string, filename: string) => void; onClose: () => void }) {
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
    <div class="replace" onClick={(e) => e.stopPropagation()}>
      <label
        class={over ? 'drop drop-over' : 'drop'}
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
        <input type="file" accept="audio/*,.mp3,.flac,.wav,.aif,.aiff" class="visually-hidden" onChange={(e) => take(e.currentTarget.files?.[0])} />
        {checking ? (
          <span>checking {file!.name}…</span>
        ) : (
          <span>
            Drop the better copy of <strong>{track.name}</strong> here, or click to pick it
          </span>
        )}
        <span class="caption">Same track, same edit. Its cues, beatgrid, play count and crates stay.</span>
      </label>

      {error && <p class="error">{error}</p>}
      {result && !result.ok && !result.quality && (
        <p class="error">
          {file?.name}: {result.problem}. Nothing was changed.
        </p>
      )}
      {result && !result.ok && result.quality && (
        <div class="verdict">
          <p class="verdict-label">Quality</p>
          <p>
            <QualityText quality={track.quality ?? track.format.toUpperCase()} flags={track.flags ?? []} cutoff={track.cutoff_khz} />
            <span class="arrow"> → </span>
            <QualityText quality={result.quality} flags={result.flags} cutoff={result.new.cutoff_khz} />
          </p>
          <p class="verdict-label">Replace</p>
          <p class="verdict-main danger">✗ Can't replace: {result.problem}. Nothing was changed.</p>
        </div>
      )}
      {result?.ok && <Verdict track={track} result={result} canWrite={props.canWrite} why={props.why}
        onReplace={() => props.onReplace(result.id!, file!.name)} onClose={props.onClose} />}
    </div>
  );
}

/** The check, most important first: is the copy better, does it line up, what mastering does next. */
function Verdict(props: { track: Track; result: ReplaceCheck; canWrite: boolean; why: string; onReplace: () => void; onClose: () => void }) {
  const { track: t, result: r } = props;
  const oldBad = !!t.redownload;
  const sameQuality = !r.redownload && !oldBad && t.cutoff_khz !== undefined && Math.abs(r.new.cutoff_khz - t.cutoff_khz) < 0.5;
  const better = !r.redownload && !sameQuality;
  const durations = Math.abs(r.new_duration_s - r.old_duration_s) >= 1;
  const after = r.new.lufs + r.gain_db;
  const then = r.redownload
    ? 'Not mastered (bad copy)'
    : r.verdict === 'bring-up'
      ? `Mastered: ${r.new.lufs.toFixed(1)} → about ${after.toFixed(1)} LUFS`
      : r.verdict === 'turn-down'
        ? `Turned down: ${r.new.lufs.toFixed(1)} → about ${after.toFixed(1)} LUFS`
        : `${r.new.lufs.toFixed(1)} LUFS: nothing to do`;
  return (
    <div class="verdict">
      <p class="verdict-label">Quality</p>
      <div>
        <p>
          <QualityText quality={t.quality ?? t.format.toUpperCase()} flags={t.flags ?? []} cutoff={t.cutoff_khz} />
          <span class="arrow"> → </span>
          <QualityText quality={r.quality} flags={r.flags} cutoff={r.new.cutoff_khz} />
        </p>
        <p class={better ? 'verdict-main status-good' : sameQuality ? 'verdict-main' : 'verdict-main danger'}>
          {better ? '✓ Better copy' : sameQuality ? '= Same quality as the old file' : `✗ Not better: ${whyBad(r.flags)}. Look for another one.`}
        </p>
      </div>
      <p class="verdict-label">Replace</p>
      <p>
        ✓ Same track, same edit ·{' '}
        {r.lossless
          ? 'kept as is, no re-encode'
          : `lined up (${Math.abs(r.lag_ms).toFixed(1)} ms shift${
              r.speed_ratio !== 1 ? `, speed matched by ${Math.abs((r.speed_ratio - 1) * 100).toFixed(3)}%` : ''
            }) · written as MP3 320k`}
        {durations && (
          <span class="muted">
            {' '}· {clock(r.new_duration_s)} (old {clock(r.old_duration_s)})
          </span>
        )}
      </p>
      <p class="verdict-label">Then</p>
      <p>{then}</p>
      <div class="replace-actions verdict-actions">
        <button
          class={better ? 'btn btn-ink' : 'btn'}
          disabled={!props.canWrite}
          title={props.canWrite ? undefined : props.why}
          onClick={props.onReplace}
        >
          {better ? (r.redownload || r.verdict === 'in-range' || r.verdict === 'loud' ? 'Replace' : 'Replace and master') : 'Replace anyway'}
        </button>
        <button class="btn-link" onClick={props.onClose}>
          Cancel
        </button>
        <span class="caption">The old file stays in the backup folder; Undo puts it back.</span>
      </div>
    </div>
  );
}
