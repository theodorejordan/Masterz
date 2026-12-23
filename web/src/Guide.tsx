// "How to read", a tab of the side panel: the terms, the loudness line, the statuses and tags, in plain words.
import { Fragment } from 'preact';
import type { Settings } from './api.ts';
import { LOSSLESS_ONLY } from './api.ts';
import { flagInfo, FLAG_LABELS, LoudnessLine } from './Tracks.tsx';

export function Guide(props: { settings: Settings; defaults: Settings }) {
  const { target_lufs: target, tolerance_lu: tol, limit_budget_db: budget, punch_floor_db: floor, ceiling_dbtp: ceiling } = props.settings;
  const minimum = props.settings.min_bitrate_kbps >= LOSSLESS_ONLY ? 'lossless only' : `${props.settings.min_bitrate_kbps} kbps`;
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
          Where your tracks meet. Anything within ±{tol} ({target - tol} to {target + tol}) is left alone. Yours to set
          (recommended: {props.defaults.target_lufs}): lower lets quiet tracks join without being squashed, and you make
          it up once with the mixer gain; higher gets closer to club releases but squashes more tracks.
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
      <p class="mz-muted">
        From −20 (left) to −4 LUFS (right). The box is the target range ({target - tol} to {target + tol}). The examples
        follow your target.
      </p>
      <ul class="legend">
        <li>
          {line(target + tol * 0.1, null, false)}
          <span>In range: the dot is the track, inside the box. Left alone.</span>
        </li>
        <li>
          {line(target - 3, target - 1.5, false)}
          <span>To do: hollow dot = now, small dot = where it would go.</span>
        </li>
        <li>
          {line(target + tol * 1.3, target - tol * 0.2, true)}
          <span>Mastered: small hollow dot = before, filled dot = after.</span>
        </li>
      </ul>

      <h3>The waveform</h3>
      <dl>
        {(
          [
            ['low', 'Lows', 'Kick and bass, under 200 Hz.'],
            ['mid', 'Mids', 'Voices, chords and most melodies.'],
            ['high', 'Highs', 'Hats, cymbals and air, above 2.5 kHz.'],
          ] as const
        ).map(([band, name, text]) => (
          <Fragment key={band}>
            <dt>
              <span class="mz-band-key" data-band={band} aria-hidden="true" /> {name}
            </dt>
            <dd>{text}</dd>
          </Fragment>
        ))}
        <dt>Moving in it</dt>
        <dd>
          The brighter part is the 30 seconds Play plays: click to move it. Pinch on the trackpad to zoom, swipe sideways
          to move along; the arrows button shows the whole track again.
        </dd>
      </dl>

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
        <dt>Convert</dt>
        <dd>
          Added in another format than the one you aim for (Settings, Quality). Master converts it, in the same go as its
          loudness. Until then the row is greyed and the track isn't in Serato, which would lose its cues when the file
          changes format. Keep as FLAC (or AIFF, WAV…) puts it in Serato as it is instead.
        </dd>
        <dt>Mastered</dt>
        <dd>Done by Masterz: loudness before → after. Undo mastering puts the original back.</dd>
        <dt>Settings changed</dt>
        <dd>
          Mastered, but the settings are no longer the ones it was made with, and the new ones would do something else
          to the original. It counts as to do: Master makes it again from the original (kept in the backup), or just puts
          the original back if it now suits the settings. A track still inside the new range is left as it is.
        </dd>
        <dt>Re-download</dt>
        <dd>
          The file itself is the problem (see the yellow tags): Masterz skips it. Find a better copy and drop it on the
          track's Replace button: Masterz checks it's the same track and lines up in time with the old one (so the
          cues don't move), keeps every Serato tag, then masters it.
        </dd>
      </dl>

      <h3>Tags</h3>
      <dl class="mz-tags">
        <dt>
          <span class="b-tag b-keep">MP3 320K</span>
        </dt>
        <dd>
          The file's format and quality (data per second). "VBR": variable bitrate, the average is shown. Files below
          your minimum ({minimum}, set in Settings) are flagged.
        </dd>
        {Object.keys(FLAG_LABELS).map((key) => {
          const f = flagInfo(key, props.settings)!;
          return (
          <Fragment key={key}>
            <dt>
              <span class="b-tag" data-variant={f.warn ? 'warn' : undefined}>
                {f.label}
              </span>
            </dt>
            <dd>{f.title}.</dd>
          </Fragment>
          );
        })}
        <dt>
          <span class="b-tag">Replaced</span>
        </dt>
        <dd>
          The audio was replaced by a better copy. The old file is in the backup folder: Undo replace puts it
          back; if the new copy was mastered, Undo mastering comes first.
        </dd>
      </dl>
    </div>
  );
}
