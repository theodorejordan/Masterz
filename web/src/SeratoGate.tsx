// Serato open: the app is blocked; closed again: the library is read again before the app comes back (owner, 2026-12-14).
// A dialog that can't be closed (no button, Escape and the backdrop do nothing). BeastUI's Modal always closes: built
// here by hand on its classes until BeastUI has the option (BeastUI #31).
import { Progress } from '@beastui/preact';
import { useEffect, useLayoutEffect, useRef } from 'preact/hooks';
import type { State } from './api.ts';

const STEPS = {
  finding: 'Finding the tracks Serato changed',
  measuring: 'Measuring the tracks whose audio changed',
};

export function SeratoGate(props: { state: State | null; onRead: () => void }) {
  const open = !!props.state?.serato_running;
  const reading = props.state?.serato_reading ?? null;
  const shown = open || !!reading;
  const ref = useRef<HTMLDialogElement>(null);

  useLayoutEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (shown && !d.open) d.showModal();
    else if (!shown && d.open) d.close();
  }, [shown]);

  // Once the library was read again: the crates and the open list are reloaded
  const was = useRef(false);
  useEffect(() => {
    if (was.current && !shown) props.onRead();
    was.current = shown;
  }, [shown]);

  const pct = reading?.total ? Math.round((reading.done / reading.total) * 100) : 0;
  return (
    <dialog
      ref={ref}
      class="b-modal mz-gate"
      aria-labelledby="mz-gate-title"
      onCancel={(e) => e.preventDefault()} // Escape: stays
    >
      <header class="b-modal-head">
        <h2 class="b-modal-title" id="mz-gate-title">
          {reading ? 'Reading the library again' : 'Serato is open'}
        </h2>
      </header>
      <div class="b-modal-body">
        {reading ? (
          <>
            <Progress value={pct} aria-label="Reading the library" />
            <p class="mz-muted">
              {STEPS[reading.step]}
              {reading.total > 0 && ` · ${reading.done}/${reading.total}`}
            </p>
          </>
        ) : (
          <>
            <p>Close Serato to use Masterz.</p>
            <p class="mz-muted">
              Serato rewrites its crates and the tracks' tags when it quits. Masterz then reads the library again and
              comes back on its own.
            </p>
          </>
        )}
      </div>
    </dialog>
  );
}
