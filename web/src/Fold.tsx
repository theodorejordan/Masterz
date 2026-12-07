// A fold: a header that opens and closes its content (the changelog's versions, the demo's track list). It opens like
// a table row's detail (owner, 2026-12-07): the same height from 0 to its own, with BeastUI's duration and easing
// (the `.mz-reveal` of the table). BeastUI has no accordion yet.
import type { ComponentChildren } from 'preact';
import { useId, useState } from 'preact/hooks';

export function Fold(props: { title: ComponentChildren; end?: ComponentChildren; open?: boolean; children: ComponentChildren }) {
  const [open, setOpen] = useState(!!props.open);
  const id = useId();
  return (
    <section class="mz-fold" data-open={open || undefined}>
      <button type="button" class="mz-fold-head" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        <svg class="mz-fold-chevron" viewBox="0 0 12 12" aria-hidden="true">
          <path d="M4.5 3 7.5 6l-3 3" />
        </svg>
        <span class="mz-fold-name">{props.title}</span>
        {props.end !== undefined && <span class="mz-fold-date">{props.end}</span>}
      </button>
      <div class="mz-reveal" id={id} data-open={open || undefined} inert={!open}>
        <div class="mz-reveal-inner">
          <div class="mz-fold-body">{props.children}</div>
        </div>
      </div>
    </section>
  );
}
