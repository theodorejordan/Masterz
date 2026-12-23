// The open row's first line: what the track is, in plain words, then what that means.
import type { Settings, Track } from './api.ts';
import { MASTERABLE, statusOf } from './api.ts';

export type Verdict = { title: string; text: string };

/** A number with a real minus sign; `signed`: a plus too (a peak above 0 dBTP is the point). */
export const fig = (x: number, digits = 1, signed = false) => (x < 0 ? '−' : signed && x > 0 ? '+' : '') + Math.abs(x).toFixed(digits);

/** The target range, in LUFS. */
export const rangeOf = (s: Settings) => [s.target_lufs - s.tolerance_lu, s.target_lufs + s.tolerance_lu] as const;

const EDGE = 0.05; // under what one decimal shows
export const inRange = (lufs: number, s: Settings) => lufs >= rangeOf(s)[0] - EDGE && lufs <= rangeOf(s)[1] + EDGE;

const place = (lufs: number, s: Settings) => {
  const [lo, hi] = rangeOf(s);
  if (inRange(lufs, s)) return 'In your range';
  return lufs < lo ? `${fig(lo - lufs)} dB under your range` : `${fig(lufs - hi)} dB over your range`;
};

export function verdictOf(t: Track, s: Settings): Verdict {
  const status = statusOf(t);
  if (t.lufs === undefined && !t.masterz) return { title: 'Not analysed yet', text: 'Its loudness shows here once it is measured.' };
  if (status === 'stale')
    return {
      title: 'Mastered with other settings',
      text: t.has_backup ? 'Making it again starts from the original.' : "There's no backup of the original, so it can't be made again.",
    };
  if (t.masterz) {
    const { lufs_before: before, lufs_after: after } = t.masterz;
    const change = after - before;
    const undo = t.replaced ? ' Undo the mastering first, then the replace.' : '';
    return {
      title: Math.abs(change) < EDGE ? 'Mastered, same loudness' : `${fig(Math.abs(change))} dB ${change > 0 ? 'louder' : 'quieter'}`,
      text:
        (inRange(after, s)
          ? 'Mastered, now in your range.'
          : after < rangeOf(s)[0]
            ? 'Still under your range: more would flatten its punch.'
            : 'Still over your range: lower would only make it flatter.') + undo,
    };
  }
  if (t.left_alone) return { title: 'Left as is', text: t.left_alone };
  if (status === 'redownload') {
    const flags = t.flags ?? [];
    if (flags.includes('fake-quality')) return { title: 'Fake quality', text: `Its treble stops at ${fig(t.cutoff_khz ?? 0)} kHz: made from a worse file. A better copy is worth finding.` };
    if (flags.includes('low-bitrate')) return { title: `Low quality${t.bitrate_kbps ? `: ${t.bitrate_kbps}k` : ''}`, text: 'Below your minimum. A better copy is worth finding.' };
    return { title: 'Clipped', text: 'Distortion baked into the master. Another release is worth finding.' };
  }
  const title = place(t.lufs!, s);
  if (t.becomes) return { title, text: 'Not in Serato yet: master it to convert it, or keep it as it is.' };
  const from = t.replaced ? 'Replaced by a better copy. ' : '';
  if (status === 'todo' && !MASTERABLE.includes(t.format)) return { title, text: `${from}Masterz can't master ${t.format.toUpperCase()} yet.` };
  if (t.verdict === 'bring-up') return { title, text: `${from}Mastering brings it up, its punch kept.` };
  if (t.verdict === 'turn-down') return { title, text: `${from}Mastering turns it down, its dynamics untouched.` };
  if (t.verdict === 'loud') return { title, text: `${from}Kept loud: turning down is off in the settings.` };
  return { title, text: `${from}Nothing to do.` };
}
