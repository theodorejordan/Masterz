// The settings' folders tab: the Serato library (scan, choose, change, disconnect) and the other folders the app uses.
import { Button, Switch } from '@beastui/preact';
import { useEffect, useState } from 'preact/hooks';
import type { Folder, FolderKey, Folders } from './api.ts';
import { api } from './api.ts';
import { LibraryFinder } from './LibraryFinder.tsx';

const n = (x: number) => x.toLocaleString('en');

export function FoldersTab(props: { onChanged: (kind: FolderKey) => void }) {
  const [folders, setFolders] = useState<Folders | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.folders().then(setFolders).catch((e) => setError(e.message));
  }, []);

  const save = async (kind: FolderKey, value: string | null) => {
    const next = await api.saveFolders({ [kind]: value });
    setFolders(next);
    props.onChanged(kind);
  };

  if (!folders) return error ? <p class="b-field__error">{error}</p> : null;
  const lib = folders.serato;
  return (
    <div class="mz-fields">
      <p class="mz-lead">
        Where Masterz reads and writes. Only the Serato library is read to list your crates; the other folders are used
        when you add, replace or clean up tracks.
      </p>

      <div class="b-field">
        <span class="b-field__label">Serato library</span>
        {lib ? (
          <div class="mz-folder">
            <span class="mz-folder-path b-keep">{lib.display}</span>
            <span class="mz-muted">
              {n(lib.crates)} crates · {n(lib.tracks)} tracks{lib.where ? ` · ${lib.where}` : ''}
            </span>
            <Button
              variant="quiet"
              title="Back to the welcome screen. Nothing is deleted: Serato's files and your music stay as they are."
              onClick={() => save('serato', null).catch((e) => setError(e.message))}
            >
              Disconnect
            </Button>
          </div>
        ) : (
          <p class="mz-muted">Not connected.</p>
        )}
        <p class="b-field__hint">
          Serato keeps its <span class="b-keep">_Serato_</span> folder in your Music folder, and at the root of each external
          drive you imported music from. Scan the usual places, or choose the folder yourself.
        </p>
        <LibraryFinder compact current={lib?.path} onUse={(path) => save('serato', path)} />
      </div>

      <FolderRow
        label="Add folder"
        hint="Where tracks added from a crate are copied (named “Artist - Title”). It must be on the same drive as the Serato library, since crates point to files from the drive's root."
        folder={folders.add}
        empty="Not set: Add tracks asks for it."
        kind="add"
        onSave={save}
      />
      <FolderRow
        label="Downloads"
        hint="Add tracks opens its file dialog here (unless Soulseek is on), and a track you add is looked for here, so its download can go to the Trash once it is in the library."
        folder={folders.downloads}
        kind="downloads"
        onSave={save}
      />
      <SoulseekRow folder={folders.soulseek} usual={folders.soulseek_usual} onSave={save} />

      <div class="b-field">
        <span class="b-field__label">Backups</span>
        <div class="mz-folder">
          <span class="mz-folder-path b-keep">{folders.backup.display}</span>
        </div>
        <p class="b-field__hint">
          Every original is kept here before mastering, with the log. This one isn't a setting: moving it would cut Undo off
          from the backups already in it.
        </p>
      </div>
      {error && <p class="b-field__error">{error}</p>}
    </div>
  );
}

function FolderRow(props: {
  label: string;
  hint: string;
  folder: Folder | null;
  empty?: string;
  kind: FolderKey;
  onSave: (kind: FolderKey, value: string | null) => Promise<void>;
}) {
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const choose = async () => {
    setPicking(true);
    setError(null);
    try {
      const r = await api.pickFolder(props.kind);
      if (!r.cancelled && r.path) await props.onSave(props.kind, r.path);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPicking(false);
    }
  };
  const f = props.folder;
  return (
    <div class="b-field">
      <span class="b-field__label">{props.label}</span>
      <div class="mz-folder">
        {f ? (
          <span class="mz-folder-path b-keep">{f.display}</span>
        ) : (
          <span class="mz-muted">{props.empty}</span>
        )}
        {f?.default && <span class="mz-muted">default</span>}
        {f && !f.exists && <span class="mz-muted">not found</span>}
        <Button pending={picking} onClick={choose}>
          Choose…
        </Button>
        {f && !f.default && (
          <Button
            variant="quiet"
            onClick={() => props.onSave(props.kind, null).catch((e) => setError(e.message))}
            title={props.kind === 'add' ? 'Forget this folder' : 'Back to the usual place'}
          >
            {props.kind === 'add' ? 'Clear' : 'Reset'}
          </Button>
        )}
      </div>
      <p class="b-field__hint">{props.hint}</p>
      {error && <p class="b-field__error">{error}</p>}
    </div>
  );
}

/** Soulseek: off by default, most Serato users don't use it (owner, 2026-12-07). On: its folder (SoulseekQt's usual one
 * when it exists, else chosen) is where Add tracks opens, and its download folders are cleared once added. */
function SoulseekRow(props: {
  folder: Folder | null;
  usual: Folder;
  onSave: (kind: FolderKey, value: string | null) => Promise<void>;
}) {
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const choose = async () => {
    setPicking(true);
    setError(null);
    try {
      const r = await api.pickFolder('soulseek');
      if (!r.cancelled && r.path) await props.onSave('soulseek', r.path);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPicking(false);
    }
  };
  const turn = (on: boolean) => {
    setError(null);
    if (!on) props.onSave('soulseek', null).catch((e) => setError(e.message));
    else if (props.usual.exists) props.onSave('soulseek', props.usual.path).catch((e) => setError(e.message));
    else choose();
  };
  const f = props.folder;
  return (
    <div class="b-field">
      <Switch checked={!!f} onChange={turn}>
        I download with Soulseek
      </Switch>
      {f && (
        <div class="mz-folder">
          <span class="mz-folder-path b-keep">{f.display}</span>
          {!f.exists && <span class="mz-muted">not found</span>}
          <Button pending={picking} onClick={choose}>
            Choose…
          </Button>
        </div>
      )}
      <p class="b-field__hint">
        {f
          ? "SoulseekQt's completed downloads: Add tracks opens its file dialog there, and the user's folder is cleared away once its tracks are added."
          : 'Off: Add tracks opens on Downloads. Turn it on if you download with SoulseekQt.'}
      </p>
      {error && <p class="b-field__error">{error}</p>}
    </div>
  );
}
