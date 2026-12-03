// A file's quality in words: what it claims, what's wrong with it, how high its treble goes (the real measure).
import { FLAG_LABELS } from './Tracks.tsx';

const REDOWNLOAD = ['fake-quality', 'low-bitrate', 'clipped'];

export function QualityText(props: { quality: string; flags: string[]; cutoff?: number }) {
  const problems = props.flags.filter((f) => REDOWNLOAD.includes(f)).map((f) => FLAG_LABELS[f].label.toLowerCase());
  return (
    <span class="mz-quality">
      <span class="b-tag b-keep">{props.quality}</span>
      {problems.length > 0 && <span class="mz-danger"> {problems.join(', ')}</span>}
      {props.cutoff ? <span class="mz-muted"> · treble to {props.cutoff.toFixed(1)} kHz</span> : null}
    </span>
  );
}

/** Why a copy should be found again, in a sentence. */
export function whyBad(flags: string[]): string {
  if (flags.includes('fake-quality')) return 'it was made from a lower-quality file (its treble stops early)';
  if (flags.includes('low-bitrate')) return 'its bitrate is too low';
  if (flags.includes('clipped')) return 'its master is clipped (distortion baked in)';
  return 'it is on the re-download list';
}
