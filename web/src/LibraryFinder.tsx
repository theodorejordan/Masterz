// Finding the Serato library: scan the usual places, or point at the folder. Used by the welcome screen and by the
// settings (folders). Nothing is read until a button is pressed; nothing is written until "Use this library".
import { Button } from '@beastui/preact';
import type { ComponentChildren } from 'preact';
import { useState } from 'preact/hooks';
import type { Library } from './api.ts';
import { api } from './api.ts';

const n = (x: number) => x.toLocaleString('en');

export function LibraryFinder(props: {
  onUse: (path: string) => Promise<void>;
  current?: string | null; // the library already connected (settings)
  compact?: boolean; // in the settings: no primary button
  extra?: ComponentChildren; // more actions, after ours (the demo)
}) {
  const [libs, setLibs] = useState<Library[] | null>(null); // null: not looked yet
  const [looked, setLooked] = useState<string[]>([]);
  const [scanning, setScanning] = useState(false);
  const [picking, setPicking] = useState(false);
  const [using, setUsing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const scan = async () => {
    setScanning(true);
    setError(null);
    try {
      const r = await api.scanFolders();
      setLibs(r.libraries);
      setLooked(r.looked);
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

  const firstUsable = libs?.find((l) => !l.empty && l.path !== props.current)?.path;
  return (
    <div class="mz-finder">
      <div class="mz-finder-actions">
        <Button variant={props.compact || libs !== null ? 'secondary' : 'primary'} pending={scanning} onClick={scan}>
          {libs === null ? 'Find my Serato library' : 'Scan again'}
        </Button>
        <Button pending={picking} onClick={choose} title="Pick the _Serato_ folder, or the folder that holds it (Music, an external drive)">
          Choose the folder…
        </Button>
        {props.extra}
      </div>

      {libs !== null && libs.length === 0 && (
        <div class="mz-found">
          <p class="mz-found-title">No Serato library found</p>
          <p class="mz-muted">
            Looked in {looked.join(', ')}.
            Serato keeps its library in your Music folder, or at the root of an external drive. If it is somewhere else,
            choose the folder yourself.
          </p>
        </div>
      )}

      {libs !== null && libs.length > 0 && (
        <ul class="mz-libs">
          {libs.map((l) => (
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
      {error && (
        <p class="b-field__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
