// "How to read", a tab of the side panel: the terms, the loudness line, the statuses and tags, in plain words.
import { Fragment } from 'preact';
import type { Settings } from './api.ts';
import { FLAG_LABELS, LoudnessLine } from './Tracks.tsx';

export function Guide(props: { settings: Settings }) {
  const { target_lufs: target, tolerance_lu: tol, limit_budget_db: budget, punch_floor_db: floor, ceiling_dbtp: ceiling } = props.settings;
  const line = (from: number, to: number | null, done: boolean) => (
    <LoudnessLine from={from} to={to} done={done} target={target} tolerance={tol} />
  );
  return (
    <div class="mz-guide">
      <h3>The words</h3>
      <dl>
        <dt>Loudness (LUFS)</dt>
        <dd>
          How loud a track feels on average, measured the way ears hear. Always negative: closer to 0 is louder
          (−8 is louder than −14). 1 LU is the smallest change you notice. Club releases sit around −6 to −9.
        </dd>
        <dt>Target ({target} LUFS)</dt>
        <dd>
          Where your tracks meet. Anything within ±{tol} ({target - tol} to {target + tol}) is left alone. Lower than club
          releases, so quiet tracks can join without being squashed: make it up once with the mixer gain.
        </dd>
        <dt>Peak (dBTP)</dt>
        <dd>
          The highest point of the waveform, between samples included ("true peak"). 0 is the digital ceiling; above it
          the sound clips. Masterz keeps what it writes at −1 or below.
        </dd>
        <dt>Punch</dt>
        <dd>
          The room between the peaks and the average level, in dB. Around 12–16: kicks and snares jump out. Under 9.5:
          a dense master, loud but flat. A track brought up keeps at least {floor}: its peaks end at {ceiling}, so it
          goes up to {ceiling - floor} LUFS at most.
        </dd>
        <dt>Limiting</dt>
        <dd>
          Turning down only the highest peaks, for the moment they happen, so the rest can come up. It first brings
          peaks that are already too high under {ceiling} dBTP (safety), and only what's left makes the track louder.
          About 3 dB is transparent, 4–5 dB is usually fine on punchy tracks, 6+ softens the kick. Masterz uses {budget}{' '}
          dB at most.
        </dd>
      </dl>

      <h3>The loudness line</h3>
      <p class="mz-muted">From −20 (left) to −4 LUFS (right). The box is the target range.</p>
      <ul class="legend">
        <li>
          {line(-10.9, null, false)}
          <span>In range: the dot is the track, inside the box. Left alone.</span>
        </li>
        <li>
          {line(-14, -12.5, false)}
          <span>To do: hollow dot = now, small dot = where it would go.</span>
        </li>
        <li>
          {line(-9.7, -11.2, true)}
          <span>Mastered: small hollow dot = before, filled dot = after.</span>
        </li>
      </ul>

      <h3>Status</h3>
      <dl>
        <dt>Bring up</dt>
        <dd>
          Quieter than the range: volume up + at most {budget} dB of limiting, up to {Math.min(target, ceiling - floor)}{' '}
          LUFS. Very quiet tracks can stay a little below: their kick is already at the ceiling.
        </dd>
        <dt>Turn down</dt>
        <dd>
          Louder than the range: volume down only. For MP3 it's lossless (no re-encoding, in 1.5 dB steps). Dense
          masters only go down to the top of the range ({target + tol}): turned down, they sound flatter still.
        </dd>
        <dt>Mastered</dt>
        <dd>Done by Masterz: loudness before → after. Undo puts the original back.</dd>
        <dt>Re-download</dt>
        <dd>
          The file itself is the problem (see the yellow tags): Masterz skips it. Find a better copy and drop it on the
          track's Replace button: Masterz checks it's the same track and lines up in time with the old one (so the
          cues don't move), keeps every Serato tag, then masters it.
        </dd>
      </dl>

      <h3>Tags</h3>
      <dl>
        <dt>
          <span class="b-tag b-keep">MP3 320K</span>
        </dt>
        <dd>
          The file's format and quality (data per second). 320K or WAV/FLAC: full quality. "VBR": variable bitrate,
          the average is shown.
        </dd>
        {Object.entries(FLAG_LABELS).map(([key, f]) => (
          <Fragment key={key}>
            <dt>
              <span class="b-tag" data-variant={f.warn ? 'warn' : undefined}>
                {f.label}
              </span>
            </dt>
            <dd>{f.title}.</dd>
          </Fragment>
        ))}
        <dt>
          <span class="b-tag">Replaced</span>
        </dt>
        <dd>
          The audio was replaced by a better copy. The old file is in the backup folder: Undo first removes the
          mastering of the new copy, then puts the old file back.
        </dd>
      </dl>
    </div>
  );
}
