// Replace a track by a better copy: drop the file, Masterz checks it lines up with the old one, then replace.
import { useState } from 'preact/hooks';
import type { ReplaceCheck, Track } from './api.ts';
import { api } from './api.ts';
import { FLAG_LABELS } from './Tracks.tsx';

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

export function ReplacePanel(props: { track: Track; canWrite: boolean; why: string; onReplace: (id: string) => void; onClose: () => void }) {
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
  const warnings = (result?.flags ?? []).filter((f) => FLAG_LABELS[f]?.warn);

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
      {result && !result.ok && (
        <p class="error">
          {file?.name}: {result.problem}. Nothing was changed.
        </p>
      )}
      {result?.ok && (
        <div class="replace-result">
          <p>
            <span class="status-mastered">✓ Same track</span>
            {' · '}
            {result.lossless ? 'lines up exactly, kept as is' : `lines up after a ${Math.abs(result.lag_ms).toFixed(1)} ms shift (re-encoded once, 320k)`}
            {' · '}
            <span class="tag">{result.quality}</span>
            {warnings.map((f) => (
              <span key={f} class="tag tag-warn" title={FLAG_LABELS[f].title}>
                {FLAG_LABELS[f].label}
              </span>
            ))}
            {' · '}
            {clock(result.new_duration_s)} <span class="muted">(old {clock(result.old_duration_s)})</span>
          </p>
          {result.redownload && <p class="danger">This copy is on the re-download list too: it will be replaced but not mastered.</p>}
          <p class="caption">The old file is kept in the backup folder; Undo puts it back.</p>
          <div class="replace-actions">
            <button class="btn btn-ink" disabled={!props.canWrite} title={props.canWrite ? undefined : props.why} onClick={() => props.onReplace(result.id!)}>
              Replace and master
            </button>
            <button class="btn-link" onClick={props.onClose}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
