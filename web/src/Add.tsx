// Add downloaded tracks to the open crate: each file is checked first (quality, already in the library);
// the good ones are added straight away (caps, mastered, into the crate), the others wait for a decision here.
import { Button } from '@beastui/preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import type { AddCheck, AddFormat } from './api.ts';
import { api } from './api.ts';
import { QualityText, whyBad } from './Quality.tsx';

/** A file to add: dropped on the list (a File) or chosen in the Mac's dialog (a path). */
export type Source = File | string;
const nameOf = (s: Source) => (typeof s === 'string' ? s.split('/').pop()! : s.name);

type Row = { file: Source; check?: AddCheck; error?: string; settled?: boolean };

const clean = (c: AddCheck) => c.ok && !c.redownload && !c.duplicate;

export function AddPanel(props: {
  crate: string;
  files: Source[];
  format: AddFormat;
  busy: boolean;
  seratoOpen: boolean;
  onAdd: (items: { id: string; filename: string }[]) => void;
  onClose: () => void;
}) {
  const [rows, setRows] = useState<Row[]>([]);
  const queued = useRef<{ id: string; filename: string }[]>([]);

  // Check the files one after the other; each good one is queued to be added
  useEffect(() => {
    let stop = false;
    const list: Row[] = props.files.map((file) => ({ file }));
    setRows(list);
    (async () => {
      for (const row of list) {
        try {
          row.check =
            typeof row.file === 'string'
              ? await api.checkAddPath(props.crate, row.file, props.format)
              : await api.checkAdd(props.crate, row.file, props.format);
          if (clean(row.check)) {
            row.settled = true;
            queued.current.push({ id: row.check.id!, filename: row.check.filename });
          }
        } catch (e) {
          row.error = (e as Error).message;
        }
        if (stop) return;
        setRows([...list]);
      }
    })();
    return () => {
      stop = true;
    };
  }, [props.files]);

  // Add what's queued as soon as no job runs
  const checking = rows.some((r) => !r.check && !r.error);
  useEffect(() => {
    if (checking || props.busy || queued.current.length === 0) return;
    props.onAdd(queued.current);
    queued.current = [];
  }, [checking, props.busy, rows]);

  const decide = (row: Row, add: boolean) => {
    row.settled = true;
    if (add && row.check?.id) queued.current.push({ id: row.check.id, filename: row.check.filename });
    setRows([...rows]);
  };

  const done = rows.filter((r) => r.check && clean(r.check)).length;
  const open = rows.filter((r) => !r.settled && (r.check || r.error));
  const current = rows.find((r) => !r.check && !r.error);

  // Nothing left to decide or to add: the panel goes
  useEffect(() => {
    if (!checking && open.length === 0 && rows.length > 0 && queued.current.length === 0) props.onClose();
  }, [checking, open.length, rows.length, props.busy]);

  return (
    <div class="mz-add" role="status">
      <p>
        {current ? (
          <>
            checking {rows.indexOf(current) + 1}/{rows.length} · <strong>{nameOf(current.file)}</strong>…
          </>
        ) : (
          <>{rows.length} checked</>
        )}
        {done > 0 && <span class="mz-muted"> · {done} good, added</span>}
        <span class="grow" />
        <button type="button" class="mz-link" onClick={props.onClose}>
          Close
        </button>
      </p>
      {props.seratoOpen && done > 0 && (
        <p class="mz-muted">Serato is open: they go into the crate as soon as you close it.</p>
      )}
      {open.map((r) => {
        const c = r.check;
        return (
          <div class="mz-add-row" key={nameOf(r.file)}>
            <span class="mz-add-name">{c?.name || nameOf(r.file)}</span>
            {r.error || (c && !c.ok) ? (
              <span class="b-field__error">{r.error ?? c!.problem}. Not added.</span>
            ) : (
              c && (
                <>
                  <QualityText quality={c.quality} flags={c.flags} cutoff={c.cutoff_khz} />
                  <span class="mz-danger">
                    {c.redownload ? `· ${whyBad(c.flags)}: look for another copy` : `· already in the library: ${c.duplicate!.split('/').pop()}`}
                  </span>
                  <span class="grow" />
                  <Button onClick={() => decide(r, true)}>Add anyway</Button>
                </>
              )
            )}
            <button type="button" class="mz-link" onClick={() => decide(r, false)}>
              {c?.ok ? 'Skip' : 'OK'}
            </button>
          </div>
        );
      })}
    </div>
  );
}
