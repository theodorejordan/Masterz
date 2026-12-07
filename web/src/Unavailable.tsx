// A button that can't be used here and says why (owner, 2026-12-07: in the demo, Add and Replace are shown greyed, not
// hidden). A native `disabled` button fires no event, so no tooltip can open on it; `aria-disabled` keeps the focus and
// the hover, and BeastUI's CSS greys it like a disabled one. BeastUI #23 asks for this in the system: this local
// piece goes when it ships.
import { Tooltip } from '@beastui/preact';
import type { ComponentChildren } from 'preact';

// BeastUI's <Button> sets aria-disabled itself (for `pending`) and would drop ours: the same classes on a plain button.
export function UnavailableButton(props: {
  why: string;
  children: ComponentChildren;
  variant?: 'primary' | 'secondary' | 'quiet' | 'danger';
  class?: string;
  'aria-label'?: string;
}) {
  return (
    <Tooltip content={props.why}>
      <button
        type="button"
        class={['b-btn', props.class].filter(Boolean).join(' ')}
        data-variant={props.variant ?? 'secondary'}
        aria-disabled="true"
        aria-label={props['aria-label']}
        onClick={(e) => e.stopPropagation()}
      >
        {props.children}
      </button>
    </Tooltip>
  );
}
