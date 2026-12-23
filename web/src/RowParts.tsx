// The parts an open row is made of, the same for the player and for Replace: a first line (what it is, what to do) and
// the figures in cells.
import type { ComponentChildren } from 'preact';

export function RowHead(props: { lead?: ComponentChildren; title: string; text: ComponentChildren; danger?: boolean; children?: ComponentChildren }) {
  return (
    <div class="mz-open-head">
      {props.lead}
      <p data-test-row-verdict>
        <span class={props.danger ? 'mz-danger' : undefined}>{props.title}</span>
        <small>{props.text}</small>
      </p>
      <div class="mz-open-actions">{props.children}</div>
    </div>
  );
}

export type Figure = { name: string; value: ComponentChildren; tone?: 'signal' | 'danger' };

export function Figures(props: { items: Figure[] }) {
  if (!props.items.length) return null;
  return (
    <dl class="mz-figures" data-test-row-figures>
      {props.items.map((f) => (
        <div key={f.name}>
          <dt>{f.name}</dt>
          <dd data-tone={f.tone}>{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}
