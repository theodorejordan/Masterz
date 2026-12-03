// Finding the Serato library: scan the usual places, or point at the folder. Used by the welcome screen and by the
// settings (folders). Nothing is read until a button is pressed; nothing is written until "Use this library".
import { Button } from '@beastui/preact';
import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import type { Library } from './api.ts';
import { api } from './api.ts';

const n = (x: number) => x.toLocaleString('en');
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

// The scan itself is instant. The places it looked in are shown one after the other (about 250 ms each, 0.7 s at
// least, 1.2 s at most) so the answer reads as something that was checked, not a flash. No wait with reduced motion.
const STEP_MS = 250;
const MIN_MS = 700;
const MAX_MS = 1200;

type Place = { display: string; lib: Library | null };

export function LibraryFinder(props: {
  onUse: (path: string) => Promise<void>;
  current?: string | null; // the library already connected (settings)
  compact?: boolean; // in the settings: no primary button
  extra?: ComponentChildren; // more actions, after ours (the demo)
}) {
  const [libs, setLibs] = useState<Library[] | null>(null); // null: not looked yet
  const [places, setPlaces] = useState<Place[]>([]); // the places the last scan looked in
  const [shown, setShown] = useState(0); // while a scan is shown: the places before this one are answered, this one is "looking"
  const [scanning, setScanning] = useState(false);
  const alive = useRef(true);
  useEffect(() => () => void (alive.current = false), []);
  const [picking, setPicking] = useState(false);
  const [using, setUsing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const scan = async () => {
    setScanning(true);
    setError(null);
    try {
      const r = await api.scanFolders();
      const found = r.looked.map((display) => ({ display, lib: r.libraries.find((l) => l.display === display) ?? null }));
      setPlaces(found);
      setShown(0);
      if (!reducedMotion() && found.length) {
        const step = Math.min(MAX_MS, Math.max(MIN_MS, found.length * STEP_MS)) / found.length;
        for (let i = 1; i <= found.length; i++) {
          await sleep(step);
          if (!alive.current) return;
          setShown(i);
        }
      } else {
        setShown(found.length);
      }
      setLibs(r.libraries);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setScanning(false);
    }
  };

  const choose = async () => {
    setPicking(true);
    setError(null);
    try {
      const r = await api.pickFolder('serato');
      if (r.cancelled) return;
      if (r.error || !r.library) return setError(r.error ?? 'That folder has no Serato library.');
      const lib = r.library;
      setLibs((prev) => [lib, ...(prev ?? []).filter((l) => l.path !== lib.path)]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPicking(false);
    }
  };

  const use = async (path: string) => {
    setUsing(path);
    setError(null);
    try {
      await props.onUse(path);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUsing(null);
    }
  };

  const result = scanning ? null : libs; // the answer comes after the places have been shown
  const firstUsable = libs?.find((l) => !l.empty && l.path !== props.current)?.path;
  return (
    <div class="mz-finder">
      <div class="mz-finder-actions">
        <Button variant={props.compact || libs !== null || places.length > 0 ? 'secondary' : 'primary'} pending={scanning} onClick={scan}>
          {libs === null && places.length === 0 ? 'Find my Serato library' : 'Scan again'}
        </Button>
        <Button pending={picking} onClick={choose} title="Pick the _Serato_ folder, or the folder that holds it (Music, an external drive)">
          Choose the folder…
        </Button>
        {props.extra}
      </div>

      <div class="mz-finder-live" aria-live="polite">
        {places.length > 0 && (
          <ul class="mz-places" aria-label="Places looked in">
            {places.map((p, i) =>
              i > shown ? null : (
                <li key={p.display} class="mz-place" data-state={i === shown ? 'looking' : p.lib ? 'found' : 'none'}>
                  <span class="mz-place-mark" aria-hidden="true">
                    {i < shown && p.lib && (
                      <svg class="b-icon" viewBox="0 0 24 24">
                        <path d="M5 12.5l4.5 4.5L19 7.5" />
                      </svg>
                    )}
                  </span>
                  <span class="mz-place-path b-keep">{p.display}</span>
                  <span class="mz-muted">
                    {i === shown ? 'looking…' : p.lib ? (p.lib.empty ? 'found, empty' : 'found') : 'nothing there'}
                  </span>
                </li>
              ),
            )}
          </ul>
        )}
        {result && result.length === 0 && (
          <div class="mz-found">
            <p class="mz-found-title">No Serato library found</p>
            <p class="mz-muted">
              Serato keeps its library in your Music folder, or at the root of an external drive. If it is somewhere else,
              choose the folder yourself.
            </p>
          </div>
        )}

        {result && result.length > 0 && (
          <ul class="mz-libs">
            {result.map((l) => (
              <li key={l.path} class="mz-lib" data-empty={l.empty || undefined}>
                <span class="mz-lib-where">{l.where}</span>
                <span class="mz-lib-path b-keep">{l.display}</span>
                <span class="mz-muted">{l.empty ? 'empty library' : `${n(l.crates)} crates · ${n(l.tracks)} tracks`}</span>
                {l.path === props.current ? (
                  <span class="mz-muted mz-lib-act">connected</span>
                ) : (
                  <Button
                    class="mz-lib-act"
                    variant={!props.compact && l.path === firstUsable ? 'primary' : 'secondary'}
                    disabled={l.empty || (!!using && using !== l.path)}
                    pending={using === l.path}
                    title={l.empty ? 'This library has no crates: there is nothing to read' : undefined}
                    onClick={() => use(l.path)}
                  >
                    Use this library
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      {error && (
        <p class="b-field__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
